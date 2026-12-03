"""Sidecar capture loop: rotates tcpdump PCAP chunks and converts them to NF-v2 JSONL/CSV."""
from __future__ import annotations

import argparse
import json
import os
import subprocess
import time
from pathlib import Path

from pcap_to_nfv2 import pcap_to_flows


def process_pcap(pcap_path: Path, out_dir: Path) -> int:
    flows = pcap_to_flows(pcap_path)
    if flows:
        out_file = out_dir / f"{pcap_path.stem}.jsonl"
        tmp_file = out_dir / f".{pcap_path.stem}.jsonl.tmp"
        with tmp_file.open("w", encoding="utf-8") as fh:
            for row in flows:
                fh.write(json.dumps(row) + "\n")
        tmp_file.replace(out_file)
    return len(flows)


def main():
    ap = argparse.ArgumentParser(description="Live PCAP -> NF-CSE-CIC-IDS2018-v2 extractor")
    ap.add_argument("--iface", default="eth0")
    ap.add_argument("--pcap-dir", default="/tmp/pcaps")
    ap.add_argument("--out-dir", default="/captures")
    ap.add_argument("--window", type=int, default=3, help="tcpdump rotation seconds")
    ap.add_argument("--bpf", default="ip and (tcp or udp or icmp)")
    args = ap.parse_args()

    pcap_dir = Path(args.pcap_dir)
    out_dir = Path(args.out_dir)
    pcap_dir.mkdir(parents=True, exist_ok=True)
    out_dir.mkdir(parents=True, exist_ok=True)

    # Use -Z root so tcpdump doesn't drop privileges mid-rotation on mounted dirs
    cmd = [
        "tcpdump",
        "-i",
        args.iface,
        "-nn",
        "-U",
        "-Z",
        "root",
        "-G",
        str(args.window),
        "-w",
        str(pcap_dir / "cap_%Y%m%d_%H%M%S.pcap"),
        args.bpf,
    ]
    proc = subprocess.Popen(cmd)
    print(f"[capture] started tcpdump pid={proc.pid} iface={args.iface} window={args.window}s")
    try:
        while True:
            pcaps = sorted(pcap_dir.glob("cap_*.pcap"))
            # Leave the newest pcap alone while tcpdump may still be writing to it.
            ready = pcaps[:-1] if proc.poll() is None else pcaps
            for p in ready:
                try:
                    n = process_pcap(p, out_dir)
                    print(f"[capture] {p.name} -> {n} flows")
                    p.unlink(missing_ok=True)
                except Exception as exc:  # noqa: BLE001
                    print(f"[capture] error on {p.name}: {exc}")
            if proc.poll() is not None:
                break
            time.sleep(1.0)
    finally:
        if proc.poll() is None:
            proc.terminate()
            proc.wait(timeout=5)


if __name__ == "__main__":
    main()
