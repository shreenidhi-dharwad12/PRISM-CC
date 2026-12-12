"""Serialise a trained model with the metadata needed to serve it safely.

Bundles are only ever loaded from our own versioned S3 bucket (written by the training job),
never from user uploads, because they are pickles.
"""
from __future__ import annotations

import io
import platform

import joblib

from . import features as F

SCHEMA_VERSION = 2


def dump(model, meta: dict) -> bytes:
    buf = io.BytesIO()
    joblib.dump({"schema_version": SCHEMA_VERSION, "feature_columns": F.ALL_COLS, "python": platform.python_version(),
                 "model": model, "meta": meta}, buf, compress=3)
    return buf.getvalue()


def load(data: bytes):
    obj = joblib.load(io.BytesIO(data))
    if obj.get("schema_version") != SCHEMA_VERSION:
        raise ValueError(f"bundle schema {obj.get('schema_version')} != {SCHEMA_VERSION}")
    if obj.get("feature_columns") != F.ALL_COLS:
        raise ValueError("bundle was trained with a different feature set")
    return obj["model"], obj["meta"]
