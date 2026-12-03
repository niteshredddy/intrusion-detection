"""Train / evaluate one (dataset, task, model) run.

    python -m ids_mtran.train --dataset nsl_kdd --task multi --root /path/to/data
"""
from __future__ import annotations

import argparse
import copy
import json
import os
import pickle
import time

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
import torch
import torch.nn as nn
import torch.nn.functional as F
from sklearn.metrics import accuracy_score, classification_report, confusion_matrix, precision_recall_fscore_support
from torch.utils.data import DataLoader, TensorDataset

from .data import ALL_NAMES, Preprocessor, encode_labels, load_cached, make_splits
from .model import MODEL_NAMES, build_model


class FocalLoss(nn.Module):
    """FL(p_t) = -alpha_t (1 - p_t)^gamma log(p_t)   (paper Eq. 8, multi-class form)."""

    def __init__(self, gamma: float = 2.0, alpha: torch.Tensor | None = None):
        super().__init__()
        self.gamma = gamma
        self.register_buffer("alpha", alpha if alpha is not None else None)

    def forward(self, logits, target):
        logpt = F.log_softmax(logits, dim=-1).gather(1, target[:, None]).squeeze(1)
        loss = -((1 - logpt.exp()) ** self.gamma) * logpt
        if self.alpha is not None:
            loss = loss * self.alpha[target]
        return loss.mean()


def class_alpha(y: np.ndarray, n_classes: int, power: float = 0.5) -> torch.Tensor:
    """Inverse-frequency^power weights, normalised so the average weight over training samples is 1."""
    freq = np.bincount(y, minlength=n_classes).astype(np.float64)
    freq = np.maximum(freq, 1)
    w = (1.0 / freq) ** power
    w = w / (w * freq).sum() * freq.sum()
    return torch.tensor(w, dtype=torch.float32)


@torch.no_grad()
def predict(model, loader, device, crit=None):
    model.eval()
    ys, ps, tot, n = [], [], 0.0, 0
    for xb, yb in loader:
        xb, yb = xb.to(device), yb.to(device)
        out = model(xb)
        if crit is not None:
            tot += crit(out, yb).item() * len(yb)
            n += len(yb)
        ps.append(out.argmax(1).cpu().numpy())
        ys.append(yb.cpu().numpy())
    return np.concatenate(ys), np.concatenate(ps), (tot / max(n, 1))


@torch.no_grad()
def measure_fps(model, x: torch.Tensor, device, n: int = 200) -> float:
    model.eval()
    x = x[:n].to(device)
    for i in range(min(10, len(x))):                      # warm-up
        model(x[i:i + 1])
    if device.type == "cuda":
        torch.cuda.synchronize()
    t = time.perf_counter()
    for i in range(len(x)):
        model(x[i:i + 1])
    if device.type == "cuda":
        torch.cuda.synchronize()
    return len(x) / (time.perf_counter() - t)


def metrics_block(y, p, classes, binary: bool) -> dict:
    labels = list(range(len(classes)))
    cm = confusion_matrix(y, p, labels=labels)
    N = cm.sum()
    per_class_acc = []                                    # one-vs-rest accuracy, as in the paper's per-class tables
    for i in labels:
        tp = cm[i, i]; fp = cm[:, i].sum() - tp; fn = cm[i, :].sum() - tp
        per_class_acc.append((N - fp - fn) / N)
    rep = classification_report(y, p, labels=labels, target_names=classes, output_dict=True, zero_division=0)
    for i, c in enumerate(classes):
        rep[c]["accuracy_ovr"] = float(per_class_acc[i])
    avg = "binary" if binary else "macro"
    pr, rc, f1, _ = precision_recall_fscore_support(y, p, average=avg, zero_division=0)
    wp, wr, wf, _ = precision_recall_fscore_support(y, p, average="weighted", zero_division=0)
    return dict(accuracy=accuracy_score(y, p), precision=pr, recall=rc, f1=f1,
                weighted_precision=wp, weighted_recall=wr, weighted_f1=wf,
                per_class=rep, confusion_matrix=cm.tolist())


def plot_cm(cm, classes, path):
    cm = np.array(cm)
    norm = cm / np.maximum(cm.sum(1, keepdims=True), 1)
    fig, ax = plt.subplots(figsize=(max(4, 0.7 * len(classes) + 2),) * 2)
    ax.imshow(norm, cmap="Blues", vmin=0, vmax=1)
    ax.set_xticks(range(len(classes)), classes, rotation=45, ha="right")
    ax.set_yticks(range(len(classes)), classes)
    for i in range(len(classes)):
        for j in range(len(classes)):
            ax.text(j, i, str(cm[i, j]), ha="center", va="center", fontsize=7,
                    color="white" if norm[i, j] > 0.5 else "black")
    ax.set_xlabel("Predicted"); ax.set_ylabel("True"); fig.tight_layout()
    fig.savefig(path, dpi=130); plt.close(fig)


def run(a) -> dict:
    t0 = time.time()
    torch.manual_seed(a.seed); np.random.seed(a.seed)
    device = torch.device("cuda" if torch.cuda.is_available() and not a.cpu else "cpu")
    tag = f"{a.dataset}__{a.task}__{a.model}__{a.split}" + (f"__hold-{a.holdout}" if a.holdout else "")
    out_dir = os.path.join(a.out, tag)
    os.makedirs(out_dir, exist_ok=True)
    mp = os.path.join(out_dir, "metrics.json")
    if os.path.exists(mp) and not a.force:                  # resume support: skip runs that already finished
        print(f"[{tag}] already done - skipping (use --force to redo)")
        return json.load(open(mp))["result"]

    cap = a.cap_per_class or None
    df = load_cached(a.dataset, a.root, cap, a.seed, a.split, a.drop_ports, a.cache_dir)
    tr, va, te, classes, lab = make_splits(df, a.task, a.split, a.holdout, a.seed)
    pre = Preprocessor(patch_multiple=8, outlier=a.outlier).fit(tr)
    Xtr, Xva, Xte = (torch.from_numpy(pre.transform(d)) for d in (tr, va, te))
    ytr, yva, yte = (torch.from_numpy(encode_labels(d, lab, classes)) for d in (tr, va, te))
    keep = yte >= 0                                        # drop test rows whose class was filtered out
    Xte, yte = Xte[keep], yte[keep]
    print(f"[{tag}] features={pre.n_features} side={pre.side} train/val/test={len(Xtr)}/{len(Xva)}/{len(Xte)} "
          f"classes={len(classes)} device={device}")

    mk = dict(d_model=a.d_model, n_heads=a.heads, ff_dim=a.ff_dim, n_layers=a.layers, dropout=a.dropout, channels=a.channels)
    model = build_model(a.model, len(classes), pre.side, **mk).to(device)
    alpha = None if a.alpha_power <= 0 else class_alpha(ytr.numpy(), len(classes), a.alpha_power).to(device)
    crit = FocalLoss(a.gamma, alpha).to(device) if a.loss == "focal" else nn.CrossEntropyLoss()
    val_crit = FocalLoss(a.gamma, alpha).to(device) if a.loss == "focal" else nn.CrossEntropyLoss()
    opt = torch.optim.Adam(model.parameters(), lr=a.lr, betas=(a.beta1, a.beta2))
    amp = device.type == "cuda" and not a.no_amp
    scaler = torch.cuda.amp.GradScaler(enabled=amp)

    tl = DataLoader(TensorDataset(Xtr, ytr), batch_size=a.batch, shuffle=True, drop_last=len(Xtr) > a.batch)
    vl = DataLoader(TensorDataset(Xva, yva), batch_size=1024)
    sl = DataLoader(TensorDataset(Xte, yte), batch_size=1024)

    best, best_state, bad, hist = -1.0, None, 0, []
    t_train = time.time()
    for ep in range(1, a.epochs + 1):
        t_ep = time.time()
        model.train(); run_loss, n = 0.0, 0
        for xb, yb in tl:
            xb, yb = xb.to(device), yb.to(device)
            opt.zero_grad(set_to_none=True)
            with torch.autocast(device_type=device.type, enabled=amp):
                loss = crit(model(xb), yb)
            scaler.scale(loss).backward(); scaler.step(opt); scaler.update()
            run_loss += loss.item() * len(yb); n += len(yb)
        yv, pv, vloss = predict(model, vl, device, val_crit)
        vf1 = precision_recall_fscore_support(yv, pv, average="macro", zero_division=0)[2]
        hist.append(dict(epoch=ep, train_loss=run_loss / n, val_loss=vloss, val_macro_f1=vf1,
                         val_acc=accuracy_score(yv, pv), epoch_sec=time.time() - t_ep))
        print(f"  ep {ep:3d} train {run_loss / n:.4f} val {vloss:.4f} acc {hist[-1]['val_acc']:.4f} "
              f"macroF1 {vf1:.4f} ({hist[-1]['epoch_sec']:.0f}s)")
        if vf1 > best + 1e-5:
            best, best_state, bad = vf1, copy.deepcopy(model.state_dict()), 0
        else:
            bad += 1
            if bad >= a.patience:
                print(f"  early stop at epoch {ep}"); break
        if a.max_minutes and (time.time() - t_train) / 60 > a.max_minutes:
            print(f"  time cap ({a.max_minutes} min) reached after epoch {ep}"); break

    model.load_state_dict(best_state)
    yt, pt, _ = predict(model, sl, device)
    m = metrics_block(yt, pt, classes, binary=a.task == "binary")
    fps = measure_fps(model, Xte, device)
    n_params = sum(p.numel() for p in model.parameters())

    pd.DataFrame(hist).to_csv(os.path.join(out_dir, "history.csv"), index=False)
    pd.DataFrame({k: v for k, v in m["per_class"].items() if isinstance(v, dict)}).T.to_csv(os.path.join(out_dir, "per_class.csv"))
    plot_cm(m["confusion_matrix"], classes, os.path.join(out_dir, "confusion_matrix.png"))
    h = pd.DataFrame(hist)
    plt.figure(figsize=(5, 3.5)); plt.plot(h.epoch, h.train_loss, label="train"); plt.plot(h.epoch, h.val_loss, label="val")
    plt.xlabel("Epoch"); plt.ylabel("Loss"); plt.legend(); plt.tight_layout()
    plt.savefig(os.path.join(out_dir, "loss_curve.png"), dpi=130); plt.close()
    torch.save(best_state, os.path.join(out_dir, "model.pt"))
    with open(os.path.join(out_dir, "preprocessor.pkl"), "wb") as f:
        pickle.dump(pre, f)

    res = dict(tag=tag, dataset=a.dataset, task=a.task, model=a.model, split=a.split, holdout=a.holdout,
               n_train=len(Xtr), n_test=len(Xte), n_classes=len(classes), side=pre.side, params=n_params, fps=fps,
               epochs_run=len(hist), minutes=(time.time() - t0) / 60,
               **{k: m[k] for k in ("accuracy", "precision", "recall", "f1", "weighted_f1")})
    with open(os.path.join(out_dir, "metrics.json"), "w") as f:
        json.dump(dict(args=vars(a), result=res, metrics=m, classes=classes), f, indent=2, default=float)
    row = pd.DataFrame([res])
    sp = os.path.join(a.out, "summary.csv")
    row.to_csv(sp, mode="a", header=not os.path.exists(sp), index=False)
    print(f"[{tag}] acc={res['accuracy']:.4f} P={res['precision']:.4f} R={res['recall']:.4f} F1={res['f1']:.4f} "
          f"fps={fps:.1f} ({res['minutes']:.1f} min)")
    return res


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(description="IDS-MTran training")
    p.add_argument("--dataset", default="nsl_kdd", choices=ALL_NAMES)
    p.add_argument("--task", default="multi", choices=["binary", "multi"])
    p.add_argument("--model", default="mtran", choices=MODEL_NAMES)
    p.add_argument("--root", default="./data", help="folder containing the dataset files")
    p.add_argument("--out", default="./runs")
    p.add_argument("--split", default="paper", choices=["paper", "official"],
                   help="paper: random stratified 80/20 on merged data (matches the paper's sample counts); "
                        "official: the datasets' own train/test files (NSL-KDD, UNSW-NB15)")
    p.add_argument("--holdout", default=None, help="nf_all only: NF dataset to hold out for cross-dataset testing")
    p.add_argument("--cap_per_class", type=int, default=20000, help="max rows per class for CIC/NF (0 = no cap)")
    p.add_argument("--drop_ports", action="store_true", help="drop port columns (avoids shortcut features)")
    p.add_argument("--outlier", default="clip", choices=["clip", "none"])
    # optimisation (paper values)
    p.add_argument("--epochs", type=int, default=100)
    p.add_argument("--batch", type=int, default=512)
    p.add_argument("--lr", type=float, default=1e-3)
    p.add_argument("--beta1", type=float, default=0.99)
    p.add_argument("--beta2", type=float, default=0.9999)
    p.add_argument("--patience", type=int, default=10)
    p.add_argument("--loss", default="focal", choices=["focal", "ce"])
    p.add_argument("--gamma", type=float, default=2.0)
    p.add_argument("--alpha_power", type=float, default=0.5, help="focal alpha = inverse-freq^power (0 disables)")
    # architecture (not specified in the paper)
    p.add_argument("--channels", type=int, default=32)
    p.add_argument("--d_model", type=int, default=64)
    p.add_argument("--heads", type=int, default=4)
    p.add_argument("--ff_dim", type=int, default=128)
    p.add_argument("--layers", type=int, default=2, help="stacked encoders (paper ablation: 2 is best)")
    p.add_argument("--dropout", type=float, default=0.1)
    p.add_argument("--seed", type=int, default=42)
    p.add_argument("--cpu", action="store_true")
    p.add_argument("--no_amp", action="store_true")
    p.add_argument("--force", action="store_true", help="re-run even if metrics.json already exists")
    p.add_argument("--cache_dir", default="./cache", help="where sampled datasets are cached (put it on Drive)")
    p.add_argument("--max_minutes", type=float, default=0, help="stop training a run after this many minutes (0 = no cap)")
    return p


if __name__ == "__main__":
    run(build_parser().parse_args())
