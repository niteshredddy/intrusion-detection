"""Host-side forwarder: tails captured NetFlow-v2 JSONL files and POSTs to /api/ingest.

Runs on the host (outside the internal Docker network) so the lab containers
never need outbound access to the dashboard.
"""
from __future__ import annotations

import argparse
import json
import time
import urllib.request
from pathlib import Path


def post_flows(url: str, model: str | None, flows: list[dict]) -> dict:
    payload: dict = {"flows": flows}
    if model:
        payload["model"] = model
    data = json.dumps(payload).encode("utf-8")
    req = urllib.request.Request(
        url,
        data=data,
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=10) as resp:
        return json.loads(resp.read().decode("utf-8"))


def main():
    ap = argparse.ArgumentParser(description="Forward captured NF-v2 JSONL flows to IDS dashboard")
    ap.add_argument("--dir", default="badminton_shop/captured_flows", help="Directory written by capture sidecar")
    ap.add_argument("--url", default="http://127.0.0.1:8000/api/ingest")
    ap.add_argument("--model", default=None, help="Optional model id (defaults to active NF/mock model)")
    ap.add_argument("--poll", type=float, default=1.0)
    ap.add_argument("--keep", action="store_true", help="Keep processed .jsonl files instead of removing them")
    args = ap.parse_args()

    watch = Path(args.dir)
    watch.mkdir(parents=True, exist_ok=True)
    seen: set[str] = set()
    print(f"[forwarder] watching {watch.resolve()} -> {args.url}")

    while True:
        for f in sorted(watch.glob("*.jsonl")):
            if f.name.startswith(".") or f.name in seen:
                continue
            try:
                lines = [ln for ln in f.read_text(encoding="utf-8").splitlines() if ln.strip()]
                flows = [json.loads(ln) for ln in lines]
                if flows:
                    res = post_flows(args.url, args.model, flows)
                    print(f"[forwarder] {f.name}: {len(flows)} flows -> attacks={res.get('attacks', 0)}")
                if args.keep:
                    seen.add(f.name)
                else:
                    f.unlink(missing_ok=True)
            except Exception as exc:  # noqa: BLE001
                print(f"[forwarder] failed on {f.name}: {exc}")
        time.sleep(args.poll)


if __name__ == "__main__":
    main()
