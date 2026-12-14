"""Model D - Gaussian process regression.

Matern 5/2 kernel with one length scale per feature (ARD) plus a white-noise term, on a
reduced, standardised feature set. The GP gives its own predictive variance, so the upper
bound is mean + 1.28 sigma (one-sided 90%) with no conformal correction - this lets us
compare a Bayesian interval against the conformal ones of A, B and C.
Training is cubic in the number of rows, so at most `max_rows` are used.
"""
from __future__ import annotations

import warnings

import numpy as np
from sklearn.gaussian_process import GaussianProcessRegressor
from sklearn.gaussian_process.kernels import ConstantKernel, Matern, WhiteKernel

from .base import InterferenceModel

GP_COLS = ["t_sens_cpu", "t_sens_membw", "t_sens_cache", "t_sens_io", "t_cpu_cores", "nb_cpu_cores", "nb_psi_mem",
           "nb_psi_io", "n_psi_cpu", "n_psi_mem", "n_psi_io", "n_sched_wait", "load_frac"]


class GaussianProcess(InterferenceModel):
    family = "D"
    name = "Gaussian process"
    conformal = False

    def _cols(self, X):
        return [c for c in GP_COLS if c in X.columns]

    def _fit(self, df, X, y):
        cols = self._cols(X)
        A = X[cols].to_numpy(float)
        y = np.asarray(y, float)
        rng = np.random.default_rng(self.seed)
        max_rows = self.params.get("max_rows", 400)
        if len(A) > max_rows:
            sel = rng.choice(len(A), max_rows, replace=False)
            A, y = A[sel], y[sel]
        sd = A.std(0)
        self.mu_, self.sd_ = A.mean(0), np.where(sd < 1e-3, 1.0, sd)
        self.used_cols_ = cols
        kernel = ConstantKernel(1.0, (1e-2, 1e2)) * Matern(length_scale=np.ones(len(cols)), length_scale_bounds=(1e-2, 1e3), nu=2.5) \
            + WhiteKernel(0.01, (1e-5, 1.0))
        self.gp_ = GaussianProcessRegressor(kernel=kernel, normalize_y=True, n_restarts_optimizer=0, random_state=self.seed)
        with warnings.catch_warnings():
            warnings.simplefilter("ignore")
            self.gp_.fit((A - self.mu_) / self.sd_, y)

    def _predict(self, df, X):
        A = (X[self.used_cols_].to_numpy(float) - self.mu_) / self.sd_
        m, s = self.gp_.predict(A, return_std=True)
        return m, m + 1.2816 * s

    def summary(self) -> dict:
        if not hasattr(self, "gp_"):
            return {}
        k = self.gp_.kernel_
        ls = k.k1.k2.length_scale
        return {"kernel": str(k)[:300], "length_scales": {c: round(float(v), 3) for c, v in zip(self.used_cols_, np.atleast_1d(ls), strict=False)}}
