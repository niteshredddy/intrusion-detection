"""Compare captured shop flow feature distributions against NF-CSE-CIC-IDS2018 training data.

Run before launching lab attacks to catch unit mismatches, zero-filled columns,
or extreme scale differences between live PCAP extraction and nProbe training data.
"""
from __future__ import annotations

import argparse
import json
import zipfile
from pathlib import Path

import numpy as np
import pandas as pd

from pcap_to_nfv2 import NF_V2_COLUMNS


def load_captured(path: Path) -> pd.DataFrame:
    if path.is_dir():
        files = sorted(f for f in path.glob("*.jsonl") if not f.name.startswith("."))
        rows = []
        for f in files:
            for ln in f.read_text(encoding="utf-8").splitlines():
                if ln.strip():
                    rows.append(json.loads(ln))
        return pd.DataFrame(rows)
    if path.suffix.lower() == ".jsonl":
        rows = [json.loads(ln) for ln in path.read_text(encoding="utf-8").splitlines() if ln.strip()]
        return pd.DataFrame(rows)
    return pd.read_csv(path, low_memory=False)


def load_training_sample(zip_path: Path, n_rows: int = 100_000, benign_only: bool = True) -> pd.DataFrame:
    with zipfile.ZipFile(zip_path) as zf:
        csv_name = next(
            n for n in sorted(zf.namelist())
            if n.lower().endswith(".csv") and "features" not in n.lower() and "__macosx" not in n.lower()
        )
        with zf.open(csv_name) as fh:
            df = pd.read_csv(fh, nrows=n_rows, low_memory=False)
    if benign_only and "Attack" in df.columns:
        benign = df[df["Attack"].astype(str).str.lower() == "benign"]
        if not benign.empty:
            return benign
    return df


def compare_ranges(captured: pd.DataFrame, train: pd.DataFrame) -> pd.DataFrame:
    num_cols = [c for c in NF_V2_COLUMNS if c not in ("IPV4_SRC_ADDR", "IPV4_DST_ADDR")]
    records = []
    for col in num_cols:
        if col not in captured.columns or col not in train.columns:
            records.append({"feature": col, "status": "MISSING"})
            continue
        c_vals = pd.to_numeric(captured[col], errors="coerce").replace([np.inf, -np.inf], np.nan).dropna()
        t_vals = pd.to_numeric(train[col], errors="coerce").replace([np.inf, -np.inf], np.nan).dropna()
        if c_vals.empty or t_vals.empty:
            records.append({"feature": col, "status": "EMPTY"})
            continue
        c_min, c_med, c_max = float(c_vals.min()), float(c_vals.median()), float(c_vals.max())
        t_min, t_med, t_p95, t_max = (
            float(t_vals.min()),
            float(t_vals.median()),
            float(t_vals.quantile(0.95)),
            float(t_vals.max()),
        )
        flag = "OK"
        if c_max < t_min or c_min > t_max:
            flag = "OUT_OF_TRAIN_RANGE"
        elif t_max > 0 and c_max > t_max * 10:
            flag = "ABOVE_10X_MAX"
        records.append(
            {
                "feature": col,
                "live_min": round(c_min, 2),
                "live_med": round(c_med, 2),
                "live_max": round(c_max, 2),
                "train_min": round(t_min, 2),
                "train_med": round(t_med, 2),
                "train_p95": round(t_p95, 2),
                "train_max": round(t_max, 2),
                "status": flag,
            }
        )
    return pd.DataFrame(records)


def main():
    ap = argparse.ArgumentParser(description="Compare captured shop flows against NF-CSE-CIC-IDS2018 training ranges")
    ap.add_argument("--captured", default="badminton_shop/captured_flows", help="Captured .jsonl dir, .jsonl, or .csv")
    ap.add_argument("--train-zip", default="ids_mtran_project/data/NF-CSE-CIC-IDS2018.zip")
    ap.add_argument("--train-rows", type=int, default=100_000)
    ap.add_argument("--all-classes", action="store_true", help="Compare against all training rows instead of Benign only")
    args = ap.parse_args()

    cap_df = load_captured(Path(args.captured))
    if cap_df.empty:
        raise SystemExit(f"No captured flows found in {args.captured}")
    tr_df = load_training_sample(Path(args.train_zip), n_rows=args.train_rows, benign_only=not args.all_classes)
    rep = compare_ranges(cap_df, tr_df)
    print(f"Captured flows: {len(cap_df)} | Training sample rows: {len(tr_df)}")
    print(rep.to_string(index=False))


if __name__ == "__main__":
    main()
