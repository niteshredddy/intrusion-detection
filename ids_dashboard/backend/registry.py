"""Loads trained IDS-MTran run folders ("bundles") and exposes a uniform predict() API.

A bundle is any folder under models/ that holds the three files produced by ids_mtran.train:
    model.pt   preprocessor.pkl   metrics.json     (+ optional confusion_matrix.png, loss_curve.png, history.csv)
Torch is imported lazily, so the API can start (and list models) even before the first prediction.
"""
from __future__ import annotations

import io
import json
import os
import pickle
import sys
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from ids_mtran.data import NSL_FEATURES, _strip_cols  # noqa: E402  (no torch import here)

MODELS_DIR = Path(os.environ.get("IDS_MODELS_DIR", ROOT / "models"))
DEMO_DIR = Path(os.environ.get("IDS_DEMO_DIR", ROOT / "demo_data"))
BENIGN = {"normal", "benign"}
REQUIRED = ("model.pt", "preprocessor.pkl", "metrics.json")


def is_benign(name: str) -> bool:
    return str(name).strip().lower() in BENIGN


def demo_path(dataset: str) -> Path:
    return DEMO_DIR / f"{dataset}.csv"


class Bundle:
    mock = False

    def __init__(self, folder: Path):
        self.dir = folder
        self.id = folder.name
        meta = json.loads((folder / "metrics.json").read_text())
        self.args, self.result, self.metrics, self.classes = meta["args"], meta["result"], meta["metrics"], meta["classes"]
        self.dataset, self.task = self.args["dataset"], self.args["task"]
        self.model_name, self.split = self.args["model"], self.args.get("split", "paper")
        self._model = None
        self.pre = None

    def _ensure(self):
        if self._model is not None:
            return
        import torch
        from ids_mtran.model import build_model
        with open(self.dir / "preprocessor.pkl", "rb") as f:   # only load bundles you trained yourself
            self.pre = pickle.load(f)
        a = self.args
        m = build_model(a["model"], len(self.classes), self.pre.side, d_model=a["d_model"], n_heads=a["heads"],
                        ff_dim=a["ff_dim"], n_layers=a["layers"], dropout=a["dropout"], channels=a["channels"])
        m.load_state_dict(torch.load(self.dir / "model.pt", map_location="cpu", weights_only=True))
        self._model = m.eval()

    @property
    def required_columns(self) -> list[str]:
        self._ensure()
        return list(self.pre.num_cols) + list(self.pre.cat_cols)

    def predict(self, df: pd.DataFrame) -> tuple[list[str], np.ndarray]:
        if len(df) == 0:
            return [], np.empty(0, dtype=np.float32)
        import torch
        self._ensure()
        X = torch.from_numpy(self.pre.transform(df))
        probs = []
        with torch.no_grad():
            for i in range(0, len(X), 1024):
                probs.append(torch.softmax(self._model(X[i:i + 1024]), dim=1).numpy())
        p = np.concatenate(probs)
        idx = p.argmax(1)
        return [self.classes[i] for i in idx], p.max(1)

    def summary(self) -> dict:
        r = self.result
        return dict(id=self.id, dataset=self.dataset, task=self.task, model=self.model_name, split=self.split,
                    classes=self.classes, primary=self.model_name == "mtran", mock=False,
                    accuracy=r.get("accuracy"), precision=r.get("precision"), recall=r.get("recall"),
                    f1=r.get("f1"), fps=r.get("fps"), params=r.get("params"), epochs_run=r.get("epochs_run"),
                    holdout=r.get("holdout"), has_demo=demo_path(self.dataset).exists())


class MockBundle:
    """Fake model so the dashboard can be developed/demoed before any training has finished."""
    mock = True

    def __init__(self):
        self.id, self.dataset, self.task, self.model_name, self.split = "MOCK_nsl_kdd__multi", "nsl_kdd", "multi", "mock", "paper"
        self.classes = ["DoS", "Normal", "Probe", "R2L", "U2R"]
        self.args = dict(dataset=self.dataset, task=self.task, model="mock", split="paper")
        self.result = dict(accuracy=None, precision=None, recall=None, f1=None, fps=None, params=None)
        self.metrics = dict(per_class={}, confusion_matrix=[])
        self.dir = None

    @property
    def required_columns(self):
        return ["protocol_type", "service", "src_bytes", "dst_bytes", "count"]

    def predict(self, df):
        if len(df) == 0:
            return [], np.empty(0, dtype=np.float32)
        rng = np.random.default_rng()
        n = len(df)
        pred = rng.choice(self.classes, n)
        if "__label__" in df:
            keep = rng.random(n) < 0.96
            pred = np.where(keep, df["__label__"].to_numpy(), pred)
        return [str(p) for p in pred], rng.uniform(0.82, 0.999, n)

    def summary(self):
        return dict(id=self.id, dataset=self.dataset, task=self.task, model="MOCK", split="paper", classes=self.classes,
                    primary=True, mock=True, accuracy=None, precision=None, recall=None, f1=None, fps=None,
                    params=None, epochs_run=None, holdout=None, has_demo=True)


def mock_demo_df(n: int = 1500) -> pd.DataFrame:
    rng = np.random.default_rng(7)
    lab = rng.choice(["Normal", "DoS", "Probe", "R2L", "U2R"], n, p=[.55, .2, .12, .08, .05])
    dos = lab == "DoS"
    return pd.DataFrame({
        "protocol_type": rng.choice(["tcp", "udp", "icmp"], n),
        "service": rng.choice(["http", "ftp", "smtp", "private", "domain_u"], n),
        "src_bytes": np.where(dos, rng.integers(0, 50, n), rng.integers(0, 20000, n)),
        "dst_bytes": rng.integers(0, 50000, n),
        "count": np.where(dos, rng.integers(200, 511, n), rng.integers(1, 40, n)),
        "__label__": lab,
    })


class Registry:
    def __init__(self):
        self.bundles: dict = {}
        self._demo: dict = {}
        if MODELS_DIR.exists():
            for d in sorted(p for p in MODELS_DIR.iterdir() if p.is_dir()):
                if all((d / f).exists() for f in REQUIRED):
                    try:
                        self.bundles[d.name] = Bundle(d)
                    except Exception as e:  # noqa: BLE001
                        print(f"[registry] skipped {d.name}: {e}")
        if os.environ.get("IDS_MOCK") or not self.bundles:
            m = MockBundle()
            self.bundles[m.id] = m
            print("[registry] no trained bundles found -> MOCK mode (UI preview only, predictions are fake)")

    def get(self, mid: str):
        if mid not in self.bundles:
            raise KeyError(mid)
        return self.bundles[mid]

    def demo_df(self, b):
        if b.mock:
            return self._demo.setdefault("__mock__", mock_demo_df())
        if b.dataset not in self._demo:
            p = demo_path(b.dataset)
            if not p.exists():
                return None
            self._demo[b.dataset] = _strip_cols(pd.read_csv(p, low_memory=False))
        return self._demo[b.dataset]


def read_upload(raw: bytes, b) -> pd.DataFrame:
    """CSV bytes -> DataFrame; handles NSL-KDD's header-less .txt/.csv files."""
    df = _strip_cols(pd.read_csv(io.BytesIO(raw), low_memory=False))
    if b.dataset == "nsl_kdd" and "protocol_type" not in df.columns:
        df = pd.read_csv(io.BytesIO(raw), header=None, low_memory=False)
        names = NSL_FEATURES + ["label", "difficulty"]
        df.columns = names[: df.shape[1]] if df.shape[1] <= len(names) else names + [f"x{i}" for i in range(df.shape[1] - len(names))]
    return df
