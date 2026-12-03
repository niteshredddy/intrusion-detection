"""Run many (dataset x task x model) combinations and collect results in runs/summary.csv.

    python -m ids_mtran.run_all --root /path/to/data --datasets nsl_kdd unsw_nb15 --tasks binary multi \
        --models mtran cnn lstm vit
"""
from __future__ import annotations

import argparse
import traceback

from .data import ALL_NAMES
from .model import MODEL_NAMES
from .train import build_parser, run

SUITES = {
    "main": ["mtran", "cnn", "rnn", "lstm", "vit"],
    "ablation": ["mtran_p1", "mtran_p2", "mtran_p3", "mtran_concat", "mtran"],
}


def main():
    ap = argparse.ArgumentParser(add_help=False)
    ap.add_argument("--datasets", nargs="+", default=ALL_NAMES[:-1], choices=ALL_NAMES)
    ap.add_argument("--tasks", nargs="+", default=["binary", "multi"], choices=["binary", "multi"])
    ap.add_argument("--models", nargs="+", default=None, choices=MODEL_NAMES)
    ap.add_argument("--suite", default="main", choices=list(SUITES))
    known, rest = ap.parse_known_args()
    models = known.models or SUITES[known.suite]
    base = build_parser()
    for ds in known.datasets:
        for task in known.tasks:
            for m in models:
                args = base.parse_args(rest + ["--dataset", ds, "--task", task, "--model", m])
                try:
                    run(args)
                except Exception:
                    print(f"!! FAILED {ds}/{task}/{m}")
                    traceback.print_exc()


if __name__ == "__main__":
    main()
