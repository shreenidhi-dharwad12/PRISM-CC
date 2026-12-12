"""Small HTTP service whose /work endpoint leans on one resource.

PROBE_MODE=cpu  hashing, stays in L1/L2, sensitive to CPU time and run-queue wait
PROBE_MODE=mem  random gather over a large array, sensitive to LLC and memory bandwidth
PROBE_MODE=io   write + fsync, then a random read, sensitive to disk

The amount of work per request is fixed so latency only changes when the
node gets busier, which is what we want to measure.
"""
import hashlib
import os
import random

import numpy as np
from fastapi import FastAPI

MODE = os.environ.get("PROBE_MODE", "cpu")
app = FastAPI()

_payload = os.urandom(256 * 1024)

# 256 MB of int64 is far bigger than any LLC we will meet
_big = None
if MODE == "mem":
    _big = np.arange(32 * 1024 * 1024, dtype=np.int64)
_rng = np.random.default_rng()

DATA_DIR = os.environ.get("PROBE_DATA_DIR", "/data")
_read_file = os.path.join(DATA_DIR, "read.bin")
_read_size = 128 * 1024 * 1024


def _prepare_io():
    os.makedirs(DATA_DIR, exist_ok=True)
    if not os.path.exists(_read_file) or os.path.getsize(_read_file) < _read_size:
        with open(_read_file, "wb") as f:
            chunk = os.urandom(1024 * 1024)
            for _ in range(_read_size // len(chunk)):
                f.write(chunk)


if MODE == "io":
    _prepare_io()


def work_cpu():
    h = hashlib.sha256()
    for _ in range(12):
        h.update(_payload)
    return h.hexdigest()[:8]


def work_mem():
    idx = _rng.integers(0, _big.shape[0], size=200_000)
    return int(_big[idx].sum() & 0xFFFF)


def work_io():
    path = os.path.join(DATA_DIR, f"w-{os.getpid()}.bin")
    with open(path, "wb") as f:
        f.write(_payload)
        f.flush()
        os.fsync(f.fileno())
    with open(_read_file, "rb") as f:
        f.seek(random.randrange(0, _read_size - 65536, 4096))
        return len(f.read(65536))


WORK = {"cpu": work_cpu, "mem": work_mem, "io": work_io}[MODE]


@app.get("/work")
def work():
    return {"mode": MODE, "r": WORK()}


@app.get("/healthz")
def healthz():
    return {"ok": True}
