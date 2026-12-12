"""Evaluation protocols and metrics.

Protocols
  random  one stratified 80/20 split - optimistic upper bound
  loao    leave-one-application-out: every target app is held out in turn (unseen tenants, G2)
  lono    leave-one-node-out: every node is held out in turn (new hardware)

Metrics
  mae           mean absolute error of the predicted mean slowdown
  spearman      rank correlation between predicted and measured slowdown
  pairwise_acc  for pairs of runs of the same target and load placed differently, how often
                the model orders them correctly - this is what matters for placement
  coverage_90   share of measurements below the predicted upper bound (target 0.90)
"""
from __future__ import annotations

from collections.abc import Iterator

import numpy as np
import pandas as pd
from scipy.stats import spearmanr

PROTOCOLS = ("random", "loao", "lono")


def splits(df: pd.DataFrame, protocol: str, seed: int = 7) -> Iterator[tuple[str, np.ndarray, np.ndarray]]:
    idx = np.arange(len(df))
    if protocol == "random":
        rng = np.random.default_rng(seed)
        perm = rng.permutation(idx)
        cut = int(0.8 * len(idx))
        yield "random", perm[:cut], perm[cut:]
    elif protocol in ("loao", "lono"):
        col = "target" if protocol == "loao" else "node"
        groups = df[col].to_numpy()
        for g in sorted(set(groups)):
            test = idx[groups == g]
            train = idx[groups != g]
            if len(test) and len(train):
                yield str(g), train, test
    else:
        raise ValueError(f"unknown protocol {protocol}")


def calibration_split(n: int, seed: int = 11, frac: float = 0.2) -> tuple[np.ndarray, np.ndarray]:
    rng = np.random.default_rng(seed)
    perm = rng.permutation(n)
    k = max(int(frac * n), min(20, n // 2))
    return perm[k:], perm[:k]


def pairwise_accuracy(df: pd.DataFrame, y: np.ndarray, pred: np.ndarray, min_gap: float = 0.03,
                      max_pairs: int = 20000, seed: int = 3) -> float:
    rng = np.random.default_rng(seed)
    keys = df["target"].astype(str) + "|" + df["load_frac"].round(2).astype(str)
    correct = total = 0
    for _, ix in pd.Series(np.arange(len(df)), index=keys.values).groupby(level=0):
        ii = ix.to_numpy()
        if len(ii) < 2:
            continue
        a, b = np.triu_indices(len(ii), 1)
        if len(a) > 2000:
            sel = rng.choice(len(a), 2000, replace=False)
            a, b = a[sel], b[sel]
        ya, yb = y[ii[a]], y[ii[b]]
        keep = np.abs(ya - yb) >= min_gap
        if not keep.any():
            continue
        pa, pb = pred[ii[a]][keep], pred[ii[b]][keep]
        correct += int(np.sum(np.sign(pa - pb) == np.sign(ya[keep] - yb[keep])))
        total += int(keep.sum())
        if total >= max_pairs:
            break
    return correct / total if total else float("nan")


def metrics(df: pd.DataFrame, y: np.ndarray, mean: np.ndarray, upper: np.ndarray) -> dict[str, float]:
    y, mean, upper = np.asarray(y, float), np.asarray(mean, float), np.asarray(upper, float)
    rho = spearmanr(mean, y).statistic if len(y) > 2 and np.std(mean) > 0 else float("nan")
    return {
        "mae": float(np.mean(np.abs(mean - y))),
        "spearman": float(rho),
        "pairwise_acc": float(pairwise_accuracy(df.reset_index(drop=True), y, upper)),
        "coverage_90": float(np.mean(y <= upper)),
        "n": int(len(y)),
    }
