"""Train one model family on a dataset and evaluate it under every protocol."""
from __future__ import annotations

import time

import numpy as np
import pandas as pd

from .evaluation import PROTOCOLS, metrics, splits
from .models import make


def evaluate(family: str, df: pd.DataFrame, protocols=PROTOCOLS, seed: int = 7, **params) -> dict[str, dict]:
    y = df["slowdown"].to_numpy(float)
    out: dict[str, dict] = {}
    for proto in protocols:
        means, uppers, idx, folds = [], [], [], []
        for name, tr, te in splits(df, proto, seed=seed):
            m = make(family, seed=seed, **params).fit(df.iloc[tr], y[tr])
            mu, up = m.predict(df.iloc[te])
            means.append(mu)
            uppers.append(up)
            idx.append(te)
            fold_m = metrics(df.iloc[te], y[te], mu, up)
            folds.append({"fold": name, **fold_m})
        if not idx:
            continue
        ii = np.concatenate(idx)
        res = metrics(df.iloc[ii], y[ii], np.concatenate(means), np.concatenate(uppers))
        res["folds"] = folds
        # a few points for the predicted-vs-measured plot
        sample = np.random.default_rng(seed).choice(len(ii), min(300, len(ii)), replace=False)
        res["scatter"] = [[round(float(y[ii][k]), 4), round(float(np.concatenate(means)[k]), 4),
                           str(df.iloc[ii[k]]["target"])] for k in sample]
        out[proto] = res
    return out


def train_final(family: str, df: pd.DataFrame, seed: int = 7, **params):
    t0 = time.time()
    m = make(family, seed=seed, **params).fit(df, df["slowdown"].to_numpy(float))
    return m, time.time() - t0
