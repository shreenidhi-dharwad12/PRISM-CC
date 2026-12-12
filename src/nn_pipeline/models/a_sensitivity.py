"""Model A - 8-parameter sensitivity-pressure model (interpretable baseline).

    slowdown - 1 = L * sum_r ( a_r * sens_r * P_r + b_r * P_r ),   r in {cpu, membw, cache, io}

sens_r  target's sensitivity from the micro-stressor probe
P_r     pressure on the node for resource r, built only from counter-free signals:
          cpu   node PSI cpu + run-queue wait + neighbour CPU per core
          membw node PSI memory + neighbours' memory-pressure footprint
          cache neighbours' memory-pressure footprint + their CPU per core (proxy for LLC churn)
          io    node PSI io + neighbours' io-pressure footprint
L       0.5 + load_frac (tail latency grows with the target's own load)
a_r, b_r >= 0 fitted with non-negative least squares, so every parameter reads as
"slowdown per unit of pressure".
"""
from __future__ import annotations

import numpy as np
import pandas as pd
from scipy.optimize import nnls

from .base import InterferenceModel

RES = ("cpu", "membw", "cache", "io")


def pressures(X: pd.DataFrame) -> dict[str, np.ndarray]:
    g = lambda c: X[c].to_numpy(float) if c in X else np.zeros(len(X))  # noqa: E731
    cores = np.maximum(g("n_cores"), 1.0)
    return {
        "cpu": g("n_psi_cpu") + g("n_sched_wait") + g("nb_cpu_cores") / cores,
        "membw": g("n_psi_mem") + g("nb_psi_mem"),
        "cache": g("nb_psi_mem") + 0.5 * g("nb_cpu_cores") / cores,
        "io": g("n_psi_io") + g("nb_psi_io"),
    }


class SensitivityPressure(InterferenceModel):
    family = "A"
    name = "Sensitivity-pressure (8 params)"

    def _design(self, X: pd.DataFrame) -> np.ndarray:
        P = pressures(X)
        L = 0.5 + X["load_frac"].to_numpy(float)
        cols = []
        for r in RES:
            sens = X[f"t_sens_{r}"].to_numpy(float)
            cols.append(L * sens * P[r])
        for r in RES:
            cols.append(L * P[r])
        return np.column_stack(cols)

    def _fit(self, df, X, y):
        A = self._design(X)
        self.coef_, _ = nnls(A, np.asarray(y) - 1.0)

    def _predict(self, df, X):
        m = 1.0 + self._design(X) @ self.coef_
        return m, m

    def summary(self) -> dict:
        c = getattr(self, "coef_", np.zeros(8))
        return {"params": {**{f"a_{r}": round(float(c[i]), 4) for i, r in enumerate(RES)},
                           **{f"b_{r}": round(float(c[4 + i]), 4) for i, r in enumerate(RES)}}}

