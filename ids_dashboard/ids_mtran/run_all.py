"""Run many (dataset x task x model) combinations and collect results in runs/summary.csv.

    python -m ids_mtran.run_all --root /path/to/data --datasets nsl_kdd unsw_nb15 --tasks binary multi \
        --models mtran cnn lstm vit --cache_dir ./cache

    --prepare_only   just build the sampled-data cache (no training; works on a CPU runtime)
    --budget_minutes stop starting new runs once this many minutes have passed
    Runs that already finished are skipped, so everything is safe to re-run.
"""
from __future__ import annotations

import argparse
import time
import traceback

from .data import ALL_NAMES, load_cached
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
    ap.add_argument("--budget_minutes", type=float, default=0)
    ap.add_argument("--prepare_only", action="store_true")
    known, rest = ap.parse_known_args()
    base = build_parser()

    if known.prepare_only:
        for ds in known.datasets:
            a = base.parse_args(rest + ["--dataset", ds])
            t = time.time()
            df = load_cached(ds, a.root, a.cap_per_class or None, a.seed, a.split, a.drop_ports, a.cache_dir)
            print(f"[prepare] {ds} ({a.split}): {len(df):,} rows cached in {(time.time() - t) / 60:.1f} min")
        return

    models = known.models or SUITES[known.suite]
    t0 = time.time()
    for ds in known.datasets:
        for task in known.tasks:
            for m in models:
                if known.budget_minutes and (time.time() - t0) / 60 > known.budget_minutes:
                    print(f"!! stage budget of {known.budget_minutes} min used up - stopping this stage")
                    return
                args = base.parse_args(rest + ["--dataset", ds, "--task", task, "--model", m])
                try:
                    run(args)
                except Exception:
                    print(f"!! FAILED {ds}/{task}/{m}")
                    traceback.print_exc()


if __name__ == "__main__":
    main()
