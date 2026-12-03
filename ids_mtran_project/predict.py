"""Classify raw flow records with a trained run folder.

    python predict.py --run runs/nsl_kdd__multi__mtran__paper --csv flows.csv
    python predict.py --run runs/... --csv flows.csv --out verdicts.csv
    python predict.py --run runs/... --csv KDDTest+.txt --no-header    # NSL-KDD .txt

The run folder must contain model.pt, preprocessor.pkl and metrics.json (as written by
ids_mtran.train). A CSV may contain extra columns; the columns the model was fitted on are
selected by name. Missing required columns are reported before any prediction is made.

Output: one verdict + confidence per row on stdout, and optionally a CSV with
row, prediction, confidence and is_attack.
"""
from __future__ import annotations

import argparse
import json
import os
import pickle
import sys

import numpy as np
import pandas as pd


def _read_csv(path: str, no_header: bool) -> pd.DataFrame:
    if no_header:
        df = pd.read_csv(path, header=None, low_memory=False)
        # NSL-KDD's 41 features + label + difficulty score.
        from ids_mtran.data import NSL_FEATURES
        names = NSL_FEATURES + ["label", "difficulty"]
        if df.shape[1] > len(names):
            names = names + [f"x{i}" for i in range(df.shape[1] - len(names))]
        df.columns = names[: df.shape[1]]
        return df
    return pd.read_csv(path, low_memory=False)


def _load_bundle(run_dir: str):
    import torch
    from ids_mtran.model import build_model

    with open(os.path.join(run_dir, "metrics.json")) as f:
        meta = json.load(f)
    with open(os.path.join(run_dir, "preprocessor.pkl"), "rb") as f:
        pre = pickle.load(f)  # noqa: S301 - only load bundles you trained yourself

    a = meta["args"]
    model = build_model(a["model"], len(meta["classes"]), pre.side, d_model=a["d_model"], n_heads=a["heads"],
                        ff_dim=a["ff_dim"], n_layers=a["layers"], dropout=a["dropout"], channels=a["channels"])
    state = torch.load(os.path.join(run_dir, "model.pt"), map_location="cpu", weights_only=True)
    model.load_state_dict(state)
    model.eval()
    return meta, pre, model


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--run", required=True, help="run folder (contains model.pt, preprocessor.pkl, metrics.json)")
    p.add_argument("--csv", required=True, help="raw flow records, one row per flow")
    p.add_argument("--out", help="write row,prediction,confidence,is_attack to this CSV")
    p.add_argument("--no-header", action="store_true", help="input has no header (NSL-KDD KDDTest+.txt style)")
    p.add_argument("--batch", type=int, default=1024)
    a = p.parse_args(argv)

    meta, pre, model = _load_bundle(a.run)
    classes = list(meta["classes"])
    task = meta["args"].get("task", "multi")
    df = _read_csv(a.csv, a.no_header)
    df.columns = df.columns.astype(str).str.strip()

    required = list(pre.num_cols) + list(pre.cat_cols)
    missing = [c for c in required if c not in df.columns]
    if missing:
        print(f"ERROR: {os.path.basename(a.csv)} is missing {len(missing)} column(s) this model needs:",
              file=sys.stderr)
        print("  " + ", ".join(missing[:30]), file=sys.stderr)
        return 2
    if len(df) == 0:
        print("ERROR: no rows in CSV", file=sys.stderr)
        return 2

    import torch
    X = torch.from_numpy(pre.transform(df))
    labels, conf = [], []
    with torch.no_grad():
        for i in range(0, len(X), a.batch):
            probs = torch.softmax(model(X[i:i + a.batch]), dim=1).numpy()
            idx = probs.argmax(1)
            labels.extend(classes[j] for j in idx)
            conf.extend(probs[np.arange(len(idx)), idx].tolist())

    benign = {"normal", "benign"}
    is_attack = [str(l).strip().lower() not in benign for l in labels]
    out = pd.DataFrame(dict(row=np.arange(len(df)), prediction=labels, confidence=np.round(conf, 6),
                            is_attack=is_attack))
    if a.out:
        os.makedirs(os.path.dirname(os.path.abspath(a.out)), exist_ok=True)
        out.to_csv(a.out, index=False)
        print(f"wrote {a.out}: {len(out)} rows, {sum(is_attack)} attack, {len(out) - sum(is_attack)} benign")

    # A compact per-row listing. Confidence is the softmax probability of the chosen class.
    label_w = max(len("prediction"), max(len(str(x)) for x in labels))
    print(f"{'row':>6}  {'prediction':<{label_w}}  {'confidence':>10}  attack")
    for i, (lab, c) in enumerate(zip(labels, conf)):
        print(f"{i:6d}  {str(lab):<{label_w}}  {c:10.4f}  {'yes' if is_attack[i] else 'no'}")
    print(f"\n{len(out)} rows: task={task}, model={meta['args'].get('model')}, dataset={meta['args'].get('dataset')}; "
          f"{sum(is_attack)} attack / {len(out) - sum(is_attack)} benign")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
