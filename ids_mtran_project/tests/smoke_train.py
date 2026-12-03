"""2-epoch training run on synthetic data for every dataset. Needs torch."""
import os, sys, tempfile
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from ids_mtran.train import build_parser, run
from make_synthetic import make

root, out = tempfile.mkdtemp(), tempfile.mkdtemp()
make(root)
P = build_parser()
for ds in ("nsl_kdd", "unsw_nb15", "cic_ddos2019", "nf_bot_iot", "nf_all"):
    for task in ("binary", "multi"):
        extra = ["--holdout", "nf_ton_iot"] if ds == "nf_all" else []
        run(P.parse_args(["--dataset", ds, "--task", task, "--root", root, "--out", out, "--epochs", "2",
                          "--batch", "64", "--cap_per_class", "300"] + extra))
print("SMOKE TRAIN PASSED; outputs in", out)
