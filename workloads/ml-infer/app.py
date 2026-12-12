"""Model-serving target: a random forest scoring a batch of 32 rows per request.

Tree traversal jumps around memory, so this is a mix of CPU and cache
sensitivity, similar to a lot of real inference services.
"""
import joblib
import numpy as np
from fastapi import FastAPI

app = FastAPI()
model = joblib.load("model.joblib")
rng = np.random.default_rng()


@app.get("/predict")
def predict():
    batch = rng.normal(size=(32, 40))
    p = model.predict_proba(batch)[:, 1]
    return {"mean_score": float(p.mean())}


@app.get("/healthz")
def healthz():
    return {"ok": True}
