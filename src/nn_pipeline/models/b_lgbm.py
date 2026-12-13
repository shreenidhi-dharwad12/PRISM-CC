"""Model B - LightGBM: a mean model plus a 0.9-quantile model, made valid with split conformal
(conformalised quantile regression). The default production model: fast to train, ~ms to predict."""
from __future__ import annotations

import warnings

import lightgbm as lgb
import numpy as np

from .base import InterferenceModel


class LightGBMQuantile(InterferenceModel):
    family = "B"
    name = "LightGBM + conformal"

    def _params(self, objective: str, **extra):
        p = dict(n_estimators=self.params.get("n_estimators", 300), learning_rate=self.params.get("learning_rate", 0.05),
                 num_leaves=self.params.get("num_leaves", 15), min_child_samples=self.params.get("min_child_samples", 10),
                 subsample=0.9, subsample_freq=1, colsample_bytree=0.9, reg_lambda=1.0,
                 random_state=self.seed, verbose=-1, objective=objective,
                 n_jobs=self.params.get("n_jobs", 1))   # 1 thread: workers run jobs in parallel
        p.update(extra)
        return p

    def _fit(self, df, X, y):
        with warnings.catch_warnings():
            warnings.simplefilter("ignore")
            self.mean_ = lgb.LGBMRegressor(**self._params("regression")).fit(X, y)
            self.q90_ = lgb.LGBMRegressor(**self._params("quantile", alpha=1 - self.alpha)).fit(X, y)

    def _predict(self, df, X):
        with warnings.catch_warnings():
            warnings.simplefilter("ignore")
            m = self.mean_.predict(X)
            q = self.q90_.predict(X)
        return m, np.maximum(q, m)

    def summary(self) -> dict:
        if not hasattr(self, "mean_"):
            return {}
        imp = self.mean_.booster_.feature_importance(importance_type="gain")
        total = float(imp.sum()) or 1.0
        top = sorted(zip(self.cols, imp, strict=True), key=lambda t: -t[1])[:8]
        return {"top_features": {k: round(float(v) / total, 4) for k, v in top}}

    def contributions(self, X) -> np.ndarray:
        """Per-feature SHAP-style contributions (used for the placement explanation)."""
        if not hasattr(self, "mean_"):
            raise RuntimeError("Model B must be fitted before requesting contributions")
        return self.mean_.predict(X, pred_contrib=True)
