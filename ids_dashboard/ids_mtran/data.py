"""Loading + preprocessing for NSL-KDD, UNSW-NB15, CIC-DDoS 2019 and the NetFlow (NF-*) datasets.

Everything is read straight from the files you have in Drive (zips are read in place, no unzipping).
Large datasets are sampled with an exact, uniform per-class reservoir so you never load 50M rows.
"""
from __future__ import annotations

import math
import os
import re
import zipfile
import warnings
from typing import Iterator

import numpy as np
import pandas as pd
from sklearn.model_selection import train_test_split

# --------------------------------------------------------------------------- registry
DATASETS = {
    "nsl_kdd": ["KDDTrain+.txt", "KDDTest+.txt"],
    "unsw_nb15": ["UNSW_NB15_training-set.csv", "UNSW_NB15_testing-set.csv"],
    "cic_ddos2019": ["CSV-01-12.zip", "CSV-03-11.zip"],
    "nf_bot_iot": ["NF-BoT-IoT.zip"],
    "nf_ton_iot": ["NF-ToN-IoT.zip"],
    "nf_unsw_nb15": ["NF-UNSW-NB15.zip"],
    "nf_cse_cic_ids2018": ["NF-CSE-CIC-IDS2018.zip"],
}
NF_NAMES = ["nf_bot_iot", "nf_ton_iot", "nf_unsw_nb15", "nf_cse_cic_ids2018"]
ALL_NAMES = list(DATASETS) + ["nf_all"]
BENIGN = {"normal", "benign"}

NSL_FEATURES = (
    "duration protocol_type service flag src_bytes dst_bytes land wrong_fragment urgent hot "
    "num_failed_logins logged_in num_compromised root_shell su_attempted num_root num_file_creations "
    "num_shells num_access_files num_outbound_cmds is_host_login is_guest_login count srv_count "
    "serror_rate srv_serror_rate rerror_rate srv_rerror_rate same_srv_rate diff_srv_rate "
    "srv_diff_host_rate dst_host_count dst_host_srv_count dst_host_same_srv_rate "
    "dst_host_diff_srv_rate dst_host_same_src_port_rate dst_host_srv_diff_host_rate "
    "dst_host_serror_rate dst_host_srv_serror_rate dst_host_rerror_rate dst_host_srv_rerror_rate"
).split()
assert len(NSL_FEATURES) == 41

_NSL_GROUPS = {
    "DoS": "back land neptune pod smurf teardrop apache2 udpstorm processtable worm mailbomb",
    "Probe": "ipsweep nmap portsweep satan mscan saint",
    "R2L": "ftp_write guess_passwd imap multihop phf spy warezclient warezmaster sendmail named "
           "snmpgetattack snmpguess xlock xsnoop httptunnel",
    "U2R": "buffer_overflow loadmodule perl rootkit ps sqlattack xterm",
}
NSL_ATTACK_MAP = {a: g for g, names in _NSL_GROUPS.items() for a in names.split()}
NSL_ATTACK_MAP["normal"] = "Normal"

_DROP_ALWAYS = {"unnamed: 0", "flow id", "source ip", "destination ip", "src ip", "dst ip", "timestamp",
                "simillarhttp", "ipv4_src_addr", "ipv4_dst_addr", "dataset", "id"}
_PORT_COLS = {"source port", "destination port", "src port", "dst port", "l4_src_port", "l4_dst_port"}


# --------------------------------------------------------------------------- helpers
def _strip_cols(df: pd.DataFrame) -> pd.DataFrame:
    df.columns = df.columns.astype(str).str.strip()
    return df


def _drop(df: pd.DataFrame, extra: set[str] = frozenset(), drop_ports: bool = False) -> pd.DataFrame:
    names = set(_DROP_ALWAYS) | set(extra) | (_PORT_COLS if drop_ports else set())
    keep = [c for c in df.columns if c.lower().strip() not in names]
    return df[keep]


def _iter_csv_chunks(path: str, chunksize: int = 250_000, **kw) -> Iterator[tuple[str, pd.DataFrame]]:
    """Yield (member_name, chunk) from a .csv or from every .csv inside a .zip (read in place)."""
    if path.lower().endswith(".zip"):
        with zipfile.ZipFile(path) as zf:
            members = [n for n in sorted(zf.namelist())
                       if n.lower().endswith(".csv") and "__macosx" not in n.lower()]
            if not members:
                raise FileNotFoundError(f"No .csv inside {path}. Contents: {zf.namelist()[:20]}")
            for name in members:
                with zf.open(name) as fh:
                    for ch in pd.read_csv(fh, chunksize=chunksize, low_memory=False, **kw):
                        yield name, _strip_cols(ch)
    else:
        for ch in pd.read_csv(path, chunksize=chunksize, low_memory=False, **kw):
            yield os.path.basename(path), _strip_cols(ch)


class Reservoir:
    """Exact uniform sample of at most `cap` rows per label over a stream of chunks."""

    def __init__(self, cap: int | None, seed: int):
        self.cap, self.rng, self.store = cap, np.random.default_rng(seed), {}

    def add(self, df: pd.DataFrame, label_col: str = "__label__") -> None:
        df = df.copy()
        df["__k__"] = self.rng.random(len(df))
        for lab, g in df.groupby(label_col, sort=False):
            prev = self.store.get(lab)
            if prev is not None:
                g = pd.concat([prev, g], ignore_index=True)
            if self.cap and len(g) > self.cap:
                g = g.nsmallest(self.cap, "__k__")
            self.store[lab] = g

    def frame(self) -> pd.DataFrame:
        if not self.store:
            raise RuntimeError("No rows were read.")
        return pd.concat(self.store.values(), ignore_index=True).drop(columns="__k__")


def _path(root: str, fn: str) -> str:
    p = os.path.join(root, fn)
    if not os.path.exists(p):
        raise FileNotFoundError(f"{p} not found. Check --root (looked for {fn}).")
    return p


# --------------------------------------------------------------------------- per-dataset loaders
def _load_nsl(root: str, **_) -> pd.DataFrame:
    parts = []
    for fn, split in zip(DATASETS["nsl_kdd"], ("train", "test")):
        df = pd.read_csv(_path(root, fn), header=None, names=NSL_FEATURES + ["label", "difficulty"])
        df["__split__"] = split
        parts.append(df)
    df = pd.concat(parts, ignore_index=True)
    lab = df.pop("label").astype(str).str.strip().str.lower().str.rstrip(".")
    df = df.drop(columns="difficulty")
    mapped = lab.map(NSL_ATTACK_MAP)
    if mapped.isna().any():
        warnings.warn(f"Unmapped NSL-KDD labels: {sorted(lab[mapped.isna()].unique())}; dropped.")
    df["__label__"] = mapped
    return df.dropna(subset=["__label__"]).reset_index(drop=True)


def _load_unsw(root: str, split_mode: str = "paper", drop_ports: bool = False, **_) -> pd.DataFrame:
    parts = []
    for fn, split in zip(DATASETS["unsw_nb15"], ("train", "test")):
        if split == "test" and split_mode == "paper":
            continue  # paper's Fig.5C counts == the training-set file only (175,341 rows)
        df = _strip_cols(pd.read_csv(_path(root, fn), low_memory=False))
        df["__split__"] = split
        parts.append(df)
    df = pd.concat(parts, ignore_index=True)
    lab = df["attack_cat"].fillna("Normal").astype(str).str.strip()
    lab = lab.replace({"Backdoors": "Backdoor", "": "Normal"})
    df["__label__"] = lab
    return _drop(df, {"attack_cat", "label"}, drop_ports)


def _norm_cic_label(s: str) -> str:
    s = str(s).strip()
    if s.lower() == "benign":
        return "Benign"
    s = re.sub(r"^drdos_", "", s, flags=re.I)
    if s.lower().replace("-", "").replace("_", "") == "udplag":
        return "UDPLag"
    return s


def _load_cic(root: str, cap: int | None, seed: int, drop_ports: bool = False, **_) -> pd.DataFrame:
    res = Reservoir(cap, seed)
    found = 0
    for fn in DATASETS["cic_ddos2019"]:
        p = os.path.join(root, fn)
        if not os.path.exists(p):
            warnings.warn(f"{p} missing - skipping.")
            continue
        found += 1
        for member, ch in _iter_csv_chunks(p):
            lab_col = next((c for c in ch.columns if c.lower() == "label"), None)
            if lab_col is None:
                continue
            ch["__label__"] = ch[lab_col].map(_norm_cic_label)
            res.add(_drop(ch, {"label"}, drop_ports))
    if not found:
        raise FileNotFoundError(f"No CIC-DDoS zips in {root}")
    return res.frame()


def _load_nf(root: str, name: str, cap: int | None, seed: int, drop_ports: bool = False, **_) -> pd.DataFrame:
    res = Reservoir(cap, seed)
    for _member, ch in _iter_csv_chunks(_path(root, DATASETS[name][0])):
        cols = {c.lower(): c for c in ch.columns}
        if "attack" not in cols and "label" not in cols:
            continue  # e.g. NetFlow_v2_Features.csv, the schema/description sidecar in each NF zip
        if "attack" in cols:
            lbl = ch[cols["attack"]].astype(str).str.strip()
        else:
            lbl = pd.Series(np.where(ch[cols["label"]].astype(int) == 0, "Benign", "Attack"), index=ch.index)
        ch["__label__"] = lbl.where(~lbl.str.lower().isin(BENIGN), "Benign")
        res.add(_drop(ch, {"label", "attack"}, drop_ports))
    df = res.frame()
    df["__ds__"] = name
    return df


def load_raw(name: str, root: str, cap: int | None = 20000, seed: int = 42,
             split_mode: str = "paper", drop_ports: bool = False) -> pd.DataFrame:
    """Return a DataFrame of raw features + __label__ (str), __binary__ (0/1) [+ __split__, __ds__]."""
    kw = dict(root=root, cap=cap, seed=seed, split_mode=split_mode, drop_ports=drop_ports)
    if name == "nsl_kdd":
        df = _load_nsl(**kw)
    elif name == "unsw_nb15":
        df = _load_unsw(**kw)
    elif name == "cic_ddos2019":
        df = _load_cic(**kw)
    elif name in NF_NAMES:
        df = _load_nf(name=name, **kw)
    elif name == "nf_all":
        frames = [_load_nf(name=n, **kw) for n in NF_NAMES if os.path.exists(os.path.join(root, DATASETS[n][0]))]
        if not frames:
            raise FileNotFoundError("No NF-* zips found.")
        common = set.intersection(*[set(f.columns) for f in frames])
        df = pd.concat([f[[c for c in f.columns if c in common]] for f in frames], ignore_index=True)
    else:
        raise ValueError(f"unknown dataset {name}; choose from {ALL_NAMES}")
    df["__binary__"] = (~df["__label__"].str.lower().isin(BENIGN)).astype(int)
    return df


def load_cached(name: str, root: str, cap: int | None = 20000, seed: int = 42, split_mode: str = "paper",
                drop_ports: bool = False, cache_dir: str | None = None) -> pd.DataFrame:
    """load_raw() with an on-disk cache, so the big zips are scanned once, not once per run."""
    if not cache_dir:
        return load_raw(name, root, cap, seed, split_mode, drop_ports)
    os.makedirs(cache_dir, exist_ok=True)
    path = os.path.join(cache_dir, f"{name}__cap{cap or 0}__seed{seed}__{split_mode}__ports{int(drop_ports)}.pkl")
    if os.path.exists(path):
        return pd.read_pickle(path)
    df = load_raw(name, root, cap, seed, split_mode, drop_ports)
    df.to_pickle(path)
    return df


# --------------------------------------------------------------------------- splitting
def _strat(df: pd.DataFrame, y: pd.Series, frac: float, seed: int):
    vc = y.value_counts()
    strat = y if (vc.min() >= 2 and len(vc) > 1) else None
    a, b = train_test_split(df.index, test_size=frac, random_state=seed, stratify=strat)
    return df.loc[a], df.loc[b]


def make_splits(df: pd.DataFrame, task: str = "multi", split_mode: str = "paper", holdout: str | None = None,
                seed: int = 42, test_size: float = 0.2, val_size: float = 0.1, min_class_count: int = 20):
    """Return train_df, val_df, test_df, class_names, label_col."""
    label_col = "__binary__" if task == "binary" else "__label__"
    if task == "multi":
        vc = df["__label__"].value_counts()
        rare = vc[vc < min_class_count].index
        if len(rare):
            warnings.warn(f"Dropping classes with <{min_class_count} rows: {dict(vc[rare])}")
            df = df[~df["__label__"].isin(rare)]
    if holdout:
        if "__ds__" not in df:
            raise ValueError("--holdout only works with --dataset nf_all")
        test, train_full = df[df["__ds__"] == holdout], df[df["__ds__"] != holdout]
        if test.empty:
            raise ValueError(f"holdout {holdout} not in data: {df['__ds__'].unique()}")
    elif split_mode == "official" and "__split__" in df:
        train_full, test = df[df["__split__"] == "train"], df[df["__split__"] == "test"]
    else:
        train_full, test = _strat(df, df[label_col], test_size, seed)
    train, val = _strat(train_full, train_full[label_col], val_size, seed)
    classes = ["Normal", "Attack"] if task == "binary" else sorted(df["__label__"].unique())
    return train, val, test, classes, label_col


def encode_labels(df: pd.DataFrame, label_col: str, classes: list[str]) -> np.ndarray:
    if label_col == "__binary__":
        return df[label_col].to_numpy(dtype=np.int64)
    idx = {c: i for i, c in enumerate(classes)}
    return df[label_col].map(idx).fillna(-1).to_numpy(dtype=np.int64)


# --------------------------------------------------------------------------- preprocessing
class Preprocessor:
    """Paper pipeline: one-hot -> 3-sigma outliers -> min-max -> zero-pad -> (1, side, side) matrix.

    Everything is fit on the TRAIN split only. `side` is rounded up to a multiple of `patch_multiple`
    so the three patch sizes divide it evenly.
    """

    def __init__(self, patch_multiple: int = 8, outlier: str = "clip", k: float = 3.0, max_cat: int = 50):
        self.pm, self.outlier, self.k, self.max_cat = patch_multiple, outlier, k, max_cat

    @staticmethod
    def _feat(df: pd.DataFrame) -> pd.DataFrame:
        return df[[c for c in df.columns if not c.startswith("__")]]

    def _num(self, df: pd.DataFrame) -> pd.DataFrame:
        x = df[self.num_cols].apply(pd.to_numeric, errors="coerce")
        return x.replace([np.inf, -np.inf], np.nan).astype("float64")

    def _clip(self, x: pd.DataFrame) -> pd.DataFrame:
        if self.outlier != "clip":
            return x
        return x.clip(lower=self.mu - self.k * self.sd, upper=self.mu + self.k * self.sd, axis=1)

    def fit(self, df: pd.DataFrame) -> "Preprocessor":
        df = self._feat(df)
        self.num_cols, self.cat_cols = [], []
        for c in df.columns:
            s = df[c]
            if pd.api.types.is_numeric_dtype(s) or pd.api.types.is_bool_dtype(s):
                self.num_cols.append(c)
            elif pd.to_numeric(s, errors="coerce").notna().mean() > 0.95:   # numbers stored as text (e.g. 'Infinity')
                self.num_cols.append(c)
            else:
                self.cat_cols.append(c)
        x = self._num(df)
        self.fill = x.median().fillna(0.0)
        x = x.fillna(self.fill)
        self.mu, self.sd = x.mean(), x.std(ddof=0).fillna(0.0)
        x = self._clip(x)
        self.lo, self.hi = x.min(), x.max()
        self.cats = {c: df[c].astype(str).value_counts().index[: self.max_cat].tolist() for c in self.cat_cols}
        self.n_features = len(self.num_cols) + sum(len(v) for v in self.cats.values())
        side = math.ceil(math.sqrt(self.n_features))
        self.side = int(math.ceil(side / self.pm) * self.pm)
        return self

    def transform(self, df: pd.DataFrame) -> np.ndarray:
        df = self._feat(df)
        x = self._clip(self._num(df).fillna(self.fill))
        rng = (self.hi - self.lo).replace(0, 1.0)
        x = ((x - self.lo) / rng).clip(0.0, 1.0).to_numpy(dtype=np.float32)
        blocks = [x]
        for c, cats in self.cats.items():
            codes = pd.Categorical(df[c].astype(str), categories=cats).codes
            oh = np.zeros((len(df), len(cats)), dtype=np.float32)
            ok = codes >= 0
            oh[np.nonzero(ok)[0], codes[ok]] = 1.0
            blocks.append(oh)
        flat = np.concatenate(blocks, axis=1)
        out = np.zeros((len(df), self.side * self.side), dtype=np.float32)
        out[:, : flat.shape[1]] = flat  # zero padding at the end of the sequence (paper step 4)
        return out.reshape(len(df), 1, self.side, self.side)
