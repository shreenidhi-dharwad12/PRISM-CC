"""A 'realistic' batch neighbour: endless matrix multiplies, like a training loop.

Matrix size is picked so the working set (3 x 1024 x 1024 float64 = 24 MB)
overflows a typical LLC and keeps memory bandwidth busy.
"""
import argparse
import os
import time

parser = argparse.ArgumentParser()
parser.add_argument("--threads", type=int, default=1)
parser.add_argument("--size", type=int, default=1024)
args = parser.parse_args()

# BLAS reads these when numpy is imported
os.environ["OPENBLAS_NUM_THREADS"] = str(args.threads)
os.environ["OMP_NUM_THREADS"] = str(args.threads)

import numpy as np  # noqa: E402

a = np.random.rand(args.size, args.size)
b = np.random.rand(args.size, args.size)
n = 0
t0 = time.time()
while True:
    c = a @ b
    a, c = c / c.max(), a
    n += 1
    if n % 50 == 0:
        print(f"{n} matmuls, {n / (time.time() - t0):.1f}/s", flush=True)
