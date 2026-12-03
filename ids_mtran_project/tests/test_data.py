"""Data-pipeline test (no torch needed): every dataset loads, splits, preprocesses to (N,1,side,side)."""
import os, sys, tempfile, warnings
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
warnings.simplefilter("ignore")
import numpy as np
from ids_mtran.data import ALL_NAMES, Preprocessor, encode_labels, load_raw, make_splits
from make_synthetic import make

root = tempfile.mkdtemp(); make(root)
for name in ALL_NAMES:
    for task in ("binary", "multi"):
        for mode in (("paper", "official") if name in ("nsl_kdd", "unsw_nb15") else ("paper",)):
            df = load_raw(name, root, cap=300, seed=1, split_mode=mode)
            hold = "nf_ton_iot" if name == "nf_all" else None
            tr, va, te, classes, lab = make_splits(df, task, mode, hold, seed=1, min_class_count=5)
            pre = Preprocessor().fit(tr)
            X = pre.transform(te); y = encode_labels(te, lab, classes)
            assert X.shape[1:] == (1, pre.side, pre.side) and pre.side % 8 == 0, X.shape
            assert np.isfinite(X).all() and X.min() >= 0 and X.max() <= 1
            assert (y >= 0).all(), "unlabelled rows"
            print(f"OK {name:20s} {task:6s} {mode:8s} feats={pre.n_features:4d} side={pre.side:2d} "
                  f"tr/va/te={len(tr)}/{len(va)}/{len(te)} classes={len(classes)}")
print("ALL DATA TESTS PASSED")
