"""IDS-MTran dashboard API.   Run:  uvicorn backend.app:app --reload --port 8000   (from the project root)"""
from __future__ import annotations

import asyncio
import json
import math
import os
import random
import subprocess
import threading
import time
import urllib.error
import urllib.request
from collections import deque
from contextlib import asynccontextmanager
from pathlib import Path

import numpy as np
import pandas as pd
from fastapi import FastAPI, File, Form, HTTPException, Request, UploadFile
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import FileResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

from .registry import Registry, is_benign, read_upload

ROOT_DIR = Path(__file__).resolve().parent.parent
PROJECT_ROOT = ROOT_DIR.parent
FRONTEND = ROOT_DIR / "frontend"
SHOP_DIR = PROJECT_ROOT / "badminton_shop"
CAPTURED_FLOWS_DIR = SHOP_DIR / "captured_flows"
SHOP_LOCAL_URL = os.environ.get("BADMINTON_SHOP_URL", "http://127.0.0.1:8080")
ALLOWED_FILES = {"confusion_matrix.png", "loss_curve.png"}
ALLOWED_LAB_ACTIONS = {"benign", "scan", "slowloris", "bruteforce", "synflood"}
MAX_INGEST_STORE = 20000


def is_public_demo() -> bool:
    return os.environ.get("IDS_PUBLIC_DEMO", "").strip().lower() in {"1", "true", "yes"}
reg = Registry()
_ingest_lock = threading.Lock()
_ingest_events: deque[dict] = deque(maxlen=MAX_INGEST_STORE)
_ingest_seq = 0
_capture_status: dict = {"last_ingest_ts": None, "last_error": None, "files_ingested": 0}
_lab_action_lock = threading.Lock()
_lab_action_state: dict = {
    "running": False,
    "action": None,
    "target": "172.28.0.10",
    "started_at": None,
    "finished_at": None,
    "last_rc": None,
    "last_output": "",
}
_watcher_stop = threading.Event()


def _ingest_records_sync(b, flows: list[dict]) -> dict:
    global _ingest_seq
    df = pd.DataFrame(flows)
    if not b.mock:
        missing = [c for c in b.required_columns if c not in df.columns]
        if missing:
            raise ValueError(f"missing {len(missing)} required flow field(s), e.g. {missing[:10]}")
    labels, conf = b.predict(df)
    now = time.time()
    counts: dict[str, int] = {}
    stored: list[dict] = []
    with _ingest_lock:
        for i, row in enumerate(flows):
            pred = labels[i]
            cval = float(conf[i])
            counts[pred] = counts.get(pred, 0) + 1
            _ingest_seq += 1
            ev = {
                "seq": _ingest_seq,
                "ts": _pick_ts(row, now),
                "model": b.id,
                "mock": bool(b.mock),
                "src_ip": _pick_str(row, ("IPV4_SRC_ADDR", "Source IP", "src_ip"), "unknown"),
                "dst_ip": _pick_str(row, ("IPV4_DST_ADDR", "Destination IP", "dst_ip"), ""),
                "src_port": row.get("L4_SRC_PORT", row.get("Source Port", row.get("src_port"))),
                "dst_port": row.get("L4_DST_PORT", row.get("Destination Port", row.get("dst_port"))),
                "protocol": row.get("PROTOCOL", row.get("Protocol", row.get("protocol"))),
                "in_bytes": row.get("IN_BYTES"),
                "out_bytes": row.get("OUT_BYTES"),
                "duration_ms": row.get("FLOW_DURATION_MILLISECONDS"),
                "pred": pred,
                "conf": cval,
                "attack": not is_benign(pred),
                "preview": preview(df.iloc[i]),
            }
            _ingest_events.append(ev)
            stored.append(ev)
        total_stored = len(_ingest_events)
    n_att = sum(v for k, v in counts.items() if not is_benign(k))
    return {
        "model": b.id,
        "mock": bool(b.mock),
        "n": len(stored),
        "counts": counts,
        "attacks": n_att,
        "attack_rate": n_att / max(len(stored), 1),
        "stored_total": total_stored,
        "detections": stored[-100:],
    }


def _capture_watcher_loop():
    """Consume live NF-v2 JSONL flow files written by the badminton_capture container."""
    while not _watcher_stop.is_set():
        try:
            if CAPTURED_FLOWS_DIR.exists():
                files = sorted(f for f in CAPTURED_FLOWS_DIR.glob("*.jsonl") if not f.name.startswith("."))
                for f in files:
                    if _watcher_stop.is_set():
                        break
                    lines = [ln for ln in f.read_text(encoding="utf-8").splitlines() if ln.strip()]
                    if not lines:
                        f.unlink(missing_ok=True)
                        continue
                    flows = [json.loads(ln) for ln in lines]
                    b = _default_ingest_bundle()
                    try:
                        _ingest_records_sync(b, flows)
                    except ValueError as exc:
                        _capture_status["last_error"] = (
                            f"Model '{b.id}' cannot classify captured NF-v2 shop flows ({exc}). "
                            "Train/copy an nf_cse_cic_ids2018 bundle into ids_dashboard/models/."
                        )
                        break
                    _capture_status["last_error"] = None
                    _capture_status["last_ingest_ts"] = time.time()
                    _capture_status["files_ingested"] += 1
                    f.unlink(missing_ok=True)
        except Exception as exc:  # noqa: BLE001
            _capture_status["last_error"] = str(exc)
        _watcher_stop.wait(1.0)


@asynccontextmanager
async def lifespan(_app: FastAPI):
    watch = (
        not is_public_demo()
        and os.environ.get("IDS_WATCH_CAPTURES", "1") != "0"
        and not os.environ.get("PYTEST_CURRENT_TEST")
    )
    t = None
    if watch:
        _watcher_stop.clear()
        t = threading.Thread(target=_capture_watcher_loop, daemon=True, name="capture-watcher")
        t.start()
    try:
        yield
    finally:
        _watcher_stop.set()
        if t is not None:
            t.join(timeout=2.0)


app = FastAPI(title="IDS-MTran Dashboard API", lifespan=lifespan)


def _default_ingest_bundle():
    """Prefer a trained NF-CSE-CIC-IDS2018 (or NF) model, else the first available bundle."""
    bundles = list(reg.bundles.values())
    if not bundles:
        raise HTTPException(503, "no models loaded")
    bundles.sort(
        key=lambda b: (
            b.mock,
            b.dataset != "nf_cse_cic_ids2018",
            not b.dataset.startswith("nf_"),
            b.task != "multi",
            b.model_name != "mtran",
            b.id,
        )
    )
    return bundles[0]


def _pick_str(row: dict, keys: tuple[str, ...], default: str = "") -> str:
    for k in keys:
        v = row.get(k)
        if v is not None and str(v).strip() != "":
            return str(v).strip()
    return default


def _pick_ts(row: dict, fallback: float) -> float:
    for k in ("ts", "timestamp", "FLOW_START_TS"):
        v = row.get(k)
        if v is not None:
            try:
                val = float(v)
                if math.isfinite(val) and val > 0:
                    return val
            except (TypeError, ValueError):
                pass
    return fallback


def bundle_or_404(mid: str):
    try:
        return reg.get(mid)
    except KeyError:
        raise HTTPException(404, f"unknown model '{mid}'")


def true_labels(df: pd.DataFrame, b) -> tuple[list[str] | None, list[str] | None]:
    """(task-level true label, detailed true label) from a demo/uploaded frame, or (None, None)."""
    if "__label__" not in df:
        return None, None
    detail = df["__label__"].astype(str).tolist()
    if b.task == "binary":
        return ["Normal" if is_benign(x) else "Attack" for x in detail], detail
    return detail, detail


def preview(row: pd.Series, k: int = 4) -> dict:
    out = {}
    for c, v in row.items():
        if str(c).startswith("__"):
            continue
        val = v.item() if hasattr(v, "item") else v
        if isinstance(val, (float, np.floating)):
            out[str(c)] = round(float(val), 3) if math.isfinite(float(val)) else None
        elif pd.isna(val):
            out[str(c)] = None
        else:
            out[str(c)] = val
        if len(out) >= k:
            break
    return out


# ------------------------------------------------------------------ info endpoints
@app.get("/api/health")
def health():
    return dict(
        ok=True,
        models=len(reg.bundles),
        mock=any(b.mock for b in reg.bundles.values()),
        public_demo=is_public_demo(),
    )


@app.get("/api/models")
def models():
    items = [b.summary() for b in reg.bundles.values()]
    items.sort(key=lambda m: (not m["primary"], m["dataset"], m["task"], m["model"]))
    return items


@app.get("/api/models/{mid}/metrics")
def metrics(mid: str):
    b = bundle_or_404(mid)
    return dict(summary=b.summary(), result=b.result, metrics=b.metrics, classes=b.classes, args=b.args)


@app.get("/api/models/{mid}/history")
def history(mid: str):
    b = bundle_or_404(mid)
    if b.mock or not (b.dir / "history.csv").exists():
        return []
    return pd.read_csv(b.dir / "history.csv").to_dict("records")


@app.get("/api/models/{mid}/files/{name}")
def files(mid: str, name: str):
    b = bundle_or_404(mid)
    if b.mock or name not in ALLOWED_FILES or not (b.dir / name).exists():
        raise HTTPException(404, "not found")
    return FileResponse(b.dir / name)


@app.get("/api/compare")
def compare(dataset: str, task: str, split: str | None = None):
    rows = [b.summary() for b in reg.bundles.values()
            if b.dataset == dataset and b.task == task and (split is None or b.split == split)]
    rows.sort(key=lambda r: r["model"])
    return rows


# ------------------------------------------------------------------ prediction
class One(BaseModel):
    model: str
    record: dict


@app.post("/api/predict")
async def predict_one(body: One):
    b = bundle_or_404(body.model)
    df = pd.DataFrame([body.record])
    missing = [c for c in b.required_columns if c not in df.columns]
    if missing:
        raise HTTPException(400, f"missing fields: {missing[:15]}")
    labels, conf = await run_in_threadpool(b.predict, df)
    return dict(prediction=labels[0], confidence=float(conf[0]), is_attack=not is_benign(labels[0]))


@app.post("/api/predict/batch")
async def predict_batch(model: str = Form(...), file: UploadFile = File(...), max_rows: int = Form(50000)):
    b = bundle_or_404(model)
    if max_rows < 1:
        raise HTTPException(400, "max_rows must be >= 1")
    raw = await file.read()
    try:
        df = read_upload(raw, b)
    except Exception as e:  # noqa: BLE001
        raise HTTPException(400, f"could not read CSV: {e}")
    df = df.head(max_rows).reset_index(drop=True)
    if df.empty:
        raise HTTPException(400, "CSV contains no flow rows")
    missing = [c for c in b.required_columns if c not in df.columns]
    if missing:
        raise HTTPException(400, f"CSV is missing {len(missing)} column(s) this model needs, e.g. {missing[:10]}")
    labels, conf = await run_in_threadpool(b.predict, df)
    counts: dict[str, int] = {}
    for l in labels:
        counts[l] = counts.get(l, 0) + 1
    n_att = sum(v for k, v in counts.items() if not is_benign(k))
    out = dict(n=len(df), counts=counts, attacks=n_att, attack_rate=n_att / max(len(df), 1),
               mean_confidence=float(np.mean(conf)), truncated=len(df) > 5000)
    true, _ = true_labels(df, b)
    if true is not None:
        out["accuracy"] = float(np.mean([t == p for t, p in zip(true, labels)]))
    rows = []
    for i in range(min(len(df), 5000)):
        rows.append(dict(i=i, pred=labels[i], conf=float(conf[i]), attack=not is_benign(labels[i]),
                         true=true[i] if true else None, preview=preview(df.iloc[i])))
    out["rows"] = rows
    return out


# ------------------------------------------------------------------ live demo (Server-Sent Events)
@app.get("/api/demo/stream")
async def demo_stream(request: Request, model: str, rate: float = 4.0, attack_share: float = 0.3):
    b = bundle_or_404(model)
    df = reg.demo_df(b)
    if df is None or "__label__" not in df:
        raise HTTPException(404, f"No demo data for '{b.dataset}'. Run scripts/make_demo_samples.py (see README).")
    rate = float(min(max(rate, 0.5), 40.0))
    share = float(min(max(attack_share, 0.0), 1.0))
    benign_mask = df["__label__"].astype(str).map(is_benign).to_numpy()
    benign_idx, attack_idx = np.flatnonzero(benign_mask), np.flatnonzero(~benign_mask)
    if len(attack_idx) == 0 or len(benign_idx) == 0:
        raise HTTPException(400, "demo data needs both normal and attack rows")
    rng = random.Random()
    dt = 0.2

    async def gen():
        yield f"event: ready\ndata: {json.dumps(dict(model=b.id, rate=rate, share=share))}\n\n"
        acc, i = 0.0, 0
        while not await request.is_disconnected():
            acc += rate * dt
            n = int(acc)
            acc -= n
            if n:
                pick = [int(rng.choice(attack_idx) if rng.random() < share else rng.choice(benign_idx)) for _ in range(n)]
                sub = df.iloc[pick].reset_index(drop=True)
                labels, conf = await run_in_threadpool(b.predict, sub)
                true, detail = true_labels(sub, b)
                now = time.time()
                for j in range(n):
                    ev = dict(i=i, ts=now, true=true[j], detail=detail[j], pred=labels[j], conf=float(conf[j]),
                              correct=true[j] == labels[j], attack=not is_benign(labels[j]),
                              preview=preview(sub.iloc[j]))
                    i += 1
                    yield f"data: {json.dumps(ev)}\n\n"
            await asyncio.sleep(dt)

    return StreamingResponse(gen(), media_type="text/event-stream",
                             headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"})


class IngestRequest(BaseModel):
    model: str | None = None
    flows: list[dict]


def _check_ingest_token(request: Request):
    token = os.environ.get("IDS_INGEST_TOKEN", "").strip()
    if token and request.headers.get("x-ingest-token", "") != token:
        raise HTTPException(401, "invalid or missing X-Ingest-Token")


@app.post("/api/ingest")
async def ingest_flows(body: IngestRequest, request: Request):
    _check_ingest_token(request)
    if not body.flows:
        raise HTTPException(400, "flows list must not be empty")
    if len(body.flows) > 10000:
        raise HTTPException(400, "maximum 10,000 flows per ingest batch")
    b = bundle_or_404(body.model) if body.model else _default_ingest_bundle()
    try:
        res = await run_in_threadpool(_ingest_records_sync, b, body.flows)
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from exc
    _capture_status["last_error"] = None
    _capture_status["last_ingest_ts"] = time.time()
    return res


@app.get("/api/ingest/recent")
def ingest_recent(limit: int = 100):
    limit = min(max(limit, 1), 1000)
    with _ingest_lock:
        items = list(_ingest_events)
        total_seen = _ingest_seq
    attacks = sum(1 for e in items if e["attack"])
    return {
        "total_seen": total_seen,
        "stored": len(items),
        "attacks": attacks,
        "normal": len(items) - attacks,
        "items": list(reversed(items[-limit:])),
    }


@app.post("/api/ingest/clear")
def ingest_clear(request: Request):
    _check_ingest_token(request)
    global _ingest_seq
    with _ingest_lock:
        _ingest_events.clear()
        _ingest_seq = 0
    return {"ok": True}


def _group_incidents(events: list[dict], window_sec: float) -> list[dict]:
    """Group attack detections from the same (src_ip, attack_type) within window_sec."""
    attacks = [e for e in events if e["attack"]]
    attacks.sort(key=lambda e: e["ts"])
    open_groups: dict[tuple[str, str], dict] = {}
    closed: list[dict] = []

    for ev in attacks:
        key = (ev["src_ip"], ev["pred"])
        grp = open_groups.get(key)
        if grp is not None and (ev["ts"] - grp["end_ts"]) <= window_sec:
            grp["end_ts"] = max(grp["end_ts"], ev["ts"])
            grp["count"] += 1
            grp["conf_sum"] += ev["conf"]
            grp["mock"] = grp["mock"] or bool(ev.get("mock"))
            if ev.get("dst_ip"):
                grp["dst_ips"].add(ev["dst_ip"])
        else:
            if grp is not None:
                closed.append(grp)
            open_groups[key] = {
                "attack_type": ev["pred"],
                "src_ip": ev["src_ip"],
                "dst_ips": {ev["dst_ip"]} if ev.get("dst_ip") else set(),
                "start_ts": ev["ts"],
                "end_ts": ev["ts"],
                "count": 1,
                "conf_sum": ev["conf"],
                "mock": bool(ev.get("mock")),
            }

    all_groups = closed + list(open_groups.values())
    all_groups.sort(key=lambda g: g["end_ts"], reverse=True)
    incidents = []
    for idx, g in enumerate(all_groups, start=1):
        dur = max(0.0, g["end_ts"] - g["start_ts"])
        conf = g["conf_sum"] / g["count"]
        dur_txt = f"{dur:.0f} s" if dur >= 1.0 or dur == 0 else f"{dur:.1f} s"
        incidents.append(
            {
                "id": f"inc-{idx}",
                "attack_type": g["attack_type"],
                "src_ip": g["src_ip"],
                "dst_ips": sorted(g["dst_ips"]),
                "start_ts": g["start_ts"],
                "end_ts": g["end_ts"],
                "duration_s": round(dur, 2),
                "count": g["count"],
                "confidence": round(conf, 4),
                "mock": g["mock"],
                "summary": f"{g['attack_type']} from {g['src_ip']}, {g['count']:,} flow{'s' if g['count'] != 1 else ''} in {dur_txt}, confidence {conf:.2f}",
            }
        )
    return incidents


@app.get("/api/incidents")
def list_incidents(window_sec: float = 60.0, min_flows: int = 1):
    window_sec = float(min(max(window_sec, 1.0), 3600.0))
    min_flows = max(min_flows, 1)
    with _ingest_lock:
        items = list(_ingest_events)
        total_seen = _ingest_seq
    incidents = [inc for inc in _group_incidents(items, window_sec) if inc["count"] >= min_flows]
    n_attack = sum(1 for e in items if e["attack"])
    by_type: dict[str, int] = {}
    for e in items:
        if e["attack"]:
            by_type[e["pred"]] = by_type.get(e["pred"], 0) + 1
    top_attack = max(by_type.items(), key=lambda kv: kv[1])[0] if by_type else None
    avg_conf = float(sum(e["conf"] for e in items) / len(items)) if items else None

    # 10-second buckets across recent ingested flows for the timeline chart.
    buckets: dict[int, dict[str, int]] = {}
    for e in items[-2000:]:
        b_ts = int(e["ts"] // 5) * 5
        slot = buckets.setdefault(b_ts, {"normal": 0, "attack": 0})
        slot["attack" if e["attack"] else "normal"] += 1
    timeline = [{"ts": k, **buckets[k]} for k in sorted(buckets)[-30:]]

    b = _default_ingest_bundle()
    return {
        "window_sec": window_sec,
        "total_seen": total_seen,
        "stored_flows": len(items),
        "attack_flows": n_attack,
        "normal_flows": len(items) - n_attack,
        "incident_count": len(incidents),
        "avg_confidence": avg_conf,
        "top_attack": top_attack,
        "by_type": by_type,
        "timeline": timeline,
        "ingest_model": {
            "id": b.id,
            "dataset": b.dataset,
            "task": b.task,
            "mock": bool(b.mock),
            "classes": b.classes,
            "attack_classes": [c for c in b.classes if not is_benign(c)],
        },
        "last_error": _capture_status["last_error"],
        "incidents": incidents,
        "recent_flows": list(reversed(items[-30:])),
    }


def _probe_shop() -> dict:
    online = False
    products = []
    # Probe the internal-only badminton_shop container via docker exec (no host port needed).
    try:
        proc = subprocess.run(
            [
                "docker",
                "exec",
                "badminton_shop",
                "python",
                "-c",
                "import urllib.request; print(urllib.request.urlopen('http://127.0.0.1:8080/api/products', timeout=1).read().decode())",
            ],
            capture_output=True,
            text=True,
            timeout=2.5,
            check=False,
        )
        if proc.returncode == 0 and proc.stdout.strip():
            products = json.loads(proc.stdout.strip()).get("products", [])
            online = True
    except (subprocess.SubprocessError, OSError, ValueError):
        online = False

    if not online:
        try:
            with urllib.request.urlopen(f"{SHOP_LOCAL_URL}/api/products", timeout=0.6) as r:
                if r.status == 200:
                    products = json.loads(r.read().decode("utf-8")).get("products", [])
                    online = True
        except (urllib.error.URLError, TimeoutError, OSError, ValueError):
            online = False

    return {
        "online": online,
        "url": None,
        "target_ip": "172.28.0.10",
        "port": 8080,
        "subnet": "172.28.0.0/24",
        "products": products,
    }


@app.get("/api/lab/status")
async def lab_status():
    public = is_public_demo()
    shop = (
        {"online": False, "url": None, "target_ip": "172.28.0.10", "port": 8080, "subnet": "172.28.0.0/24", "products": []}
        if public
        else await run_in_threadpool(_probe_shop)
    )
    pending = 0
    if not public and CAPTURED_FLOWS_DIR.exists():
        pending = sum(1 for f in CAPTURED_FLOWS_DIR.glob("*.jsonl") if not f.name.startswith("."))
    b = _default_ingest_bundle()
    with _lab_action_lock:
        act = dict(_lab_action_state)
    return {
        "public_demo": public,
        "shop": shop,
        "capture": {
            "dir": str(CAPTURED_FLOWS_DIR),
            "pending_files": pending,
            "files_ingested": _capture_status["files_ingested"],
            "last_ingest_ts": _capture_status["last_ingest_ts"],
            "last_error": _capture_status["last_error"],
        },
        "attacker": act,
        "ingest_model": {
            "id": b.id,
            "dataset": b.dataset,
            "mock": bool(b.mock),
            "attack_classes": [c for c in b.classes if not is_benign(c)],
        },
    }


class LabActionRequest(BaseModel):
    action: str


def _run_lab_action_worker(action: str):
    cmd = [
        "docker",
        "compose",
        "--profile",
        "attack",
        "run",
        "--rm",
        "attacker",
        "--mode",
        action,
        "--target",
        "172.28.0.10",
    ]
    try:
        proc = subprocess.run(
            cmd,
            cwd=str(SHOP_DIR),
            capture_output=True,
            text=True,
            timeout=120,
            check=False,
        )
        out = (proc.stdout or "") + ("\n" + proc.stderr if proc.stderr else "")
        rc = proc.returncode
    except Exception as exc:  # noqa: BLE001
        out = str(exc)
        rc = -1
    with _lab_action_lock:
        _lab_action_state["running"] = False
        _lab_action_state["finished_at"] = time.time()
        _lab_action_state["last_rc"] = rc
        _lab_action_state["last_output"] = out.strip()[-1200:]


@app.post("/api/lab/action")
def trigger_lab_action(body: LabActionRequest):
    if is_public_demo():
        raise HTTPException(403, "Lab attack runner is disabled in public demo mode")
    if body.action not in ALLOWED_LAB_ACTIONS:
        raise HTTPException(400, f"action must be one of {sorted(ALLOWED_LAB_ACTIONS)}")
    with _lab_action_lock:
        if _lab_action_state["running"]:
            raise HTTPException(409, f"lab action '{_lab_action_state['action']}' is already running")
        _lab_action_state.update(
            {
                "running": True,
                "action": body.action,
                "target": "172.28.0.10",
                "started_at": time.time(),
                "finished_at": None,
                "last_rc": None,
                "last_output": "",
            }
        )
    t = threading.Thread(target=_run_lab_action_worker, args=(body.action,), daemon=True)
    t.start()
    return {"ok": True, "action": body.action, "target": "172.28.0.10"}


app.mount("/", StaticFiles(directory=FRONTEND, html=True), name="frontend")
