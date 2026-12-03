"""IDS-MTran dashboard API.   Run:  uvicorn backend.app:app --reload --port 8000   (from the project root)"""
from __future__ import annotations

import asyncio
import json
import math
import random
import threading
import time
from collections import deque
from pathlib import Path

import numpy as np
import pandas as pd
from fastapi import FastAPI, File, Form, HTTPException, Request, UploadFile
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import FileResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

from .registry import Registry, is_benign, read_upload

app = FastAPI(title="IDS-MTran Dashboard API")
reg = Registry()
FRONTEND = Path(__file__).resolve().parent.parent / "frontend"
ALLOWED_FILES = {"confusion_matrix.png", "loss_curve.png"}
MAX_INGEST_STORE = 20000
_ingest_lock = threading.Lock()
_ingest_events: deque[dict] = deque(maxlen=MAX_INGEST_STORE)
_ingest_seq = 0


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
    return dict(ok=True, models=len(reg.bundles), mock=any(b.mock for b in reg.bundles.values()))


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


@app.post("/api/ingest")
async def ingest_flows(body: IngestRequest):
    global _ingest_seq
    if not body.flows:
        raise HTTPException(400, "flows list must not be empty")
    if len(body.flows) > 10000:
        raise HTTPException(400, "maximum 10,000 flows per ingest batch")
    b = bundle_or_404(body.model) if body.model else _default_ingest_bundle()
    df = pd.DataFrame(body.flows)
    if not b.mock:
        missing = [c for c in b.required_columns if c not in df.columns]
        if missing:
            raise HTTPException(400, f"missing {len(missing)} required flow field(s), e.g. {missing[:10]}")
    labels, conf = await run_in_threadpool(b.predict, df)
    now = time.time()
    counts: dict[str, int] = {}
    stored: list[dict] = []
    with _ingest_lock:
        for i, row in enumerate(body.flows):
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
def ingest_clear():
    global _ingest_seq
    with _ingest_lock:
        _ingest_events.clear()
        _ingest_seq = 0
    return {"ok": True}


app.mount("/", StaticFiles(directory=FRONTEND, html=True), name="frontend")
