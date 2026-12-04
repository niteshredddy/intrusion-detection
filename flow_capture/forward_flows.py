"""Host-side forwarder: tails captured NetFlow-v2 JSONL files and POSTs to /api/ingest.

Runs on the host (outside the internal Docker network) so the lab containers
never need outbound access, and can forward either to local uvicorn or a remote
Render deployment URL.
"""
from __future__ import annotations

import argparse
import json
import os
import time
import urllib.request
from pathlib import Path


def _headers(token: str | None) -> dict[str, str]:
    h = {"Content-Type": "application/json"}
    if token:
        h["X-Ingest-Token"] = token
    return h


def post_flows(url: str, model: str | None, flows: list[dict], token: str | None = None, timeout: float = 60.0) -> dict:
    payload: dict = {"flows": flows}
    if model:
        payload["model"] = model
    data = json.dumps(payload).encode("utf-8")
    req = urllib.request.Request(url, data=data, headers=_headers(token), method="POST")
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return json.loads(resp.read().decode("utf-8"))


def clear_remote(ingest_url: str, token: str | None = None, timeout: float = 30.0) -> None:
    clear_url = ingest_url.rstrip("/") + "/clear"
    req = urllib.request.Request(clear_url, data=b"", headers=_headers(token), method="POST")
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        resp.read()


def main():
    ap = argparse.ArgumentParser(description="Forward captured NF-v2 JSONL flows to IDS dashboard")
    ap.add_argument("--dir", default="badminton_shop/captured_flows", help="Directory written by capture sidecar")
    ap.add_argument("--url", default="http://127.0.0.1:8000/api/ingest")
    ap.add_argument("--model", default=None, help="Optional model id (defaults to active NF multi-class model)")
    ap.add_argument("--token", default=os.environ.get("IDS_INGEST_TOKEN", ""), help="Optional X-Ingest-Token")
    ap.add_argument("--batch-size", type=int, default=250, help="Max flows per HTTP POST")
    ap.add_argument("--timeout", type=float, default=60.0, help="HTTP timeout seconds")
    ap.add_argument("--poll", type=float, default=1.0)
    ap.add_argument("--clear", action="store_true", help="Clear existing remote incidents before forwarding")
    ap.add_argument("--keep", action="store_true", help="Keep processed .jsonl files instead of removing them")
    args = ap.parse_args()

    token = args.token.strip() or None
    watch = Path(args.dir)
    watch.mkdir(parents=True, exist_ok=True)
    if args.clear:
        clear_remote(args.url, token=token, timeout=args.timeout)
        print(f"[forwarder] cleared remote incidents at {args.url}")

    seen: set[str] = set()
    print(f"[forwarder] watching {watch.resolve()} -> {args.url}", flush=True)

    while True:
        for f in sorted(watch.glob("*.jsonl")):
            if f.name.startswith(".") or f.name in seen:
                continue
            try:
                lines = [ln for ln in f.read_text(encoding="utf-8").splitlines() if ln.strip()]
                flows = [json.loads(ln) for ln in lines]
                total_attacks = 0
                for i in range(0, len(flows), max(1, args.batch_size)):
                    chunk = flows[i : i + max(1, args.batch_size)]
                    res = post_flows(args.url, args.model, chunk, token=token, timeout=args.timeout)
                    total_attacks += int(res.get("attacks", 0))
                if flows:
                    print(f"[forwarder] {f.name}: {len(flows)} flows -> attacks={total_attacks}", flush=True)
                if args.keep:
                    seen.add(f.name)
                else:
                    f.unlink(missing_ok=True)
            except Exception as exc:  # noqa: BLE001
                print(f"[forwarder] failed on {f.name}: {exc}", flush=True)
                time.sleep(2.0)
        time.sleep(args.poll)


if __name__ == "__main__":
    main()
