"""Create demo_data/<dataset>.csv: raw test-split rows (with true labels) that the dashboard replays as 'live traffic'.

Run where your datasets are (e.g. in the Colab notebook, then download demo_data/):
    python scripts/make_demo_samples.py --dataset nsl_kdd --root /content/data --out demo_data
Use the same --split / --seed / --cap_per_class you trained with so the rows really come from the test split.
"""
import argparse
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from ids_mtran.data import ALL_NAMES, load_raw, make_splits  # noqa: E402

ap = argparse.ArgumentParser()
ap.add_argument("--dataset", required=True, choices=ALL_NAMES)
ap.add_argument("--root", required=True)
ap.add_argument("--out", default="demo_data")
ap.add_argument("--split", default="paper", choices=["paper", "official"])
ap.add_argument("--holdout", default=None)
ap.add_argument("--seed", type=int, default=42)
ap.add_argument("--cap_per_class", type=int, default=20000)
ap.add_argument("--per_class", type=int, default=300, help="max demo rows kept per class")
ap.add_argument("--drop_ports", action="store_true")
a = ap.parse_args()

df = load_raw(a.dataset, a.root, a.cap_per_class or None, a.seed, a.split, a.drop_ports)
_, _, test, _, _ = make_splits(df, "multi", a.split, a.holdout, a.seed)
demo = (test.groupby("__label__", group_keys=False)
            .apply(lambda g: g.sample(min(len(g), a.per_class), random_state=a.seed))
            .sample(frac=1.0, random_state=a.seed))
demo = demo.drop(columns=[c for c in ("__split__", "__ds__") if c in demo.columns])
os.makedirs(a.out, exist_ok=True)
path = os.path.join(a.out, f"{a.dataset}.csv")
demo.to_csv(path, index=False)
print(f"wrote {path}: {len(demo)} rows\n{demo['__label__'].value_counts().to_string()}")
