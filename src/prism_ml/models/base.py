"""Common model interface. Every family (A-D) is trained, calibrated and served the same way."""
from __future__ import annotations

import time

import numpy as np
import pandas as pd

from .. import features as F
from ..conformal import upper_offset
from ..evaluation import calibration_split


class InterferenceModel:
    family = "?"
    name = "base"
    conformal = True        # calibrate the upper bound with split conformal

    def __init__(self, feature_level: str = "full", seed: int = 0, alpha: float = 0.1, **params):
        self.feature_level = feature_level
        self.cols = F.LEVELS[feature_level]
        self.seed = seed
        self.alpha = alpha
        self.params = params
        self.offset = 0.0
        self.train_seconds = 0.0
        self.n_train = 0

    # --- to implement -----------------------------------------------------------------
    def _fit(self, df: pd.DataFrame, X: pd.DataFrame, y: np.ndarray) -> None:
        raise NotImplementedError

    def _predict(self, df: pd.DataFrame, X: pd.DataFrame) -> tuple[np.ndarray, np.ndarray]:
        """Return (mean, raw_upper) before conformal correction."""
        raise NotImplementedError

    def summary(self) -> dict:
        return {}

    # --- shared ---------------------------------------------------------------------------
    def _X(self, df: pd.DataFrame) -> pd.DataFrame:
        return F.frame(df)[self.cols]

    def fit(self, df: pd.DataFrame, y: np.ndarray) -> InterferenceModel:
        t0 = time.time()
        df = df.reset_index(drop=True)
        y = np.asarray(y, float)
        if self.conformal and len(df) >= 40:
            tr, cal = calibration_split(len(df), seed=self.seed + 11)
            self._fit(df.iloc[tr].reset_index(drop=True), self._X(df.iloc[tr]).reset_index(drop=True), y[tr])
            _, up = self._predict(df.iloc[cal].reset_index(drop=True), self._X(df.iloc[cal]).reset_index(drop=True))
            self.offset = upper_offset(y[cal], up, self.alpha)
        else:
            self._fit(df, self._X(df), y)
            self.offset = 0.0
        self.n_train = len(df)
        self.train_seconds = time.time() - t0
        return self

    def predict(self, df: pd.DataFrame) -> tuple[np.ndarray, np.ndarray]:
        df = df.reset_index(drop=True)
        mean, up = self._predict(df, self._X(df))
        mean = np.maximum(np.asarray(mean, float), 1.0)
        upper = np.maximum(np.asarray(up, float) + self.offset, mean)
        return mean, upper

    def describe(self) -> dict:
        return {"family": self.family, "name": self.name, "feature_level": self.feature_level, "seed": self.seed,
                "alpha": self.alpha, "conformal_offset": round(self.offset, 5), "n_train": self.n_train,
                "train_seconds": round(self.train_seconds, 3), **self.summary()}
