"""Split-conformal calibration of a one-sided upper bound, and Page-Hinkley drift detection."""
from __future__ import annotations

import math

import numpy as np


def upper_offset(y_cal: np.ndarray, upper_cal: np.ndarray, alpha: float = 0.1) -> float:
    """Offset q so that P(y <= upper + q) >= 1 - alpha on exchangeable data.

    Conformity score s_i = y_i - upper_i; q is the ceil((n+1)(1-alpha))/n empirical quantile.
    Works for any base upper estimate (quantile model, mean, mean + k*sigma).
    """
    s = np.asarray(y_cal, float) - np.asarray(upper_cal, float)
    n = len(s)
    if n == 0:
        return 0.0
    level = min(math.ceil((n + 1) * (1 - alpha)) / n, 1.0)
    return float(np.quantile(s, level, method="higher"))


class PageHinkley:
    """Detects an upward shift in the mean of a stream (here: prediction residuals).

    delta: tolerated drift per sample, threshold: alarm level (lambda).
    """

    def __init__(self, delta: float = 0.01, threshold: float = 1.0, min_samples: int = 20):
        self.delta, self.threshold, self.min_samples = delta, threshold, min_samples
        self.reset()

    def reset(self) -> None:
        self.n, self.mean, self.cum, self.min_cum = 0, 0.0, 0.0, 0.0

    def update(self, x: float) -> bool:
        self.n += 1
        self.mean += (x - self.mean) / self.n
        self.cum += x - self.mean - self.delta
        self.min_cum = min(self.min_cum, self.cum)
        return self.n >= self.min_samples and (self.cum - self.min_cum) > self.threshold

    def state(self) -> dict:
        return {"n": self.n, "mean": self.mean, "statistic": self.cum - self.min_cum, "threshold": self.threshold}
