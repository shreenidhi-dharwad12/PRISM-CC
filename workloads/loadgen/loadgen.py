"""Open-loop load generator for HTTP and Redis targets.

Requests are fired on a fixed schedule (rps / procs per process). Latency is
measured from the moment a request was *supposed* to start, not when it actually
did, so if the server stalls the queueing delay shows up in the numbers instead
of quietly slowing the client down (coordinated omission).

The last line printed is

    RESULT {"p50_ms": ..., "p90_ms": ..., "p99_ms": ..., ...}

which is what the collector parses out of `kubectl logs`.

Examples:
    python loadgen.py --mode http --url http://nginx:80/ --rps 500 --duration 60
    python loadgen.py --mode redis --host redis --rps 2000 --duration 60 --procs 4
    python loadgen.py --mode http --url http://probe-cpu:8080/work --rps 40 --pattern bursty
"""
import argparse
import asyncio
import json
import multiprocessing as mp
import os
import random
import sys
import time

import numpy as np

TIMEOUT_S = 2.0


def rate_at(t, base_rps, pattern, period=20.0):
    """Request rate at time t (seconds into the run)."""
    if pattern == "constant":
        return base_rps
    if pattern == "bursty":
        # alternates between 50% and 150% of the base rate, same average
        return base_rps * (1.5 if int(t // (period / 2)) % 2 else 0.5)
    raise ValueError(pattern)


async def _http_worker(args, rps, out):
    import aiohttp

    timeout = aiohttp.ClientTimeout(total=TIMEOUT_S)
    conn = aiohttp.TCPConnector(limit=args.max_inflight)
    async with aiohttp.ClientSession(timeout=timeout, connector=conn) as session:

        async def one(intended):
            ok = True
            try:
                async with session.get(args.url) as r:
                    await r.read()
                    ok = r.status < 400
            except Exception:
                ok = False
            out.append((time.perf_counter() - intended, ok))

        await _schedule(args, rps, one)


async def _redis_worker(args, rps, out):
    import redis.asyncio as aioredis

    client = aioredis.Redis(host=args.host, port=args.port, socket_timeout=TIMEOUT_S,
                            max_connections=args.max_inflight)
    value = os.urandom(1024)
    keys = [f"k{i}" for i in range(10_000)]
    await client.mset({k: value for k in keys[:1000]})
    sem = asyncio.Semaphore(args.max_inflight)

    async def one(intended):
        ok = True
        key = random.choice(keys)
        try:
            async with sem:
                if random.random() < 0.8:
                    await client.get(key)
                else:
                    await client.set(key, value)
        except Exception:
            ok = False
        out.append((time.perf_counter() - intended, ok))

    await _schedule(args, rps, one)
    await client.aclose()


async def _schedule(args, rps, one):
    """Fire `one(intended_start)` on schedule until the duration is over."""
    tasks = set()
    start = time.perf_counter()
    next_t = start
    while True:
        now = time.perf_counter()
        if now - start >= args.duration:
            break
        if next_t > now:
            await asyncio.sleep(next_t - now)
        t = asyncio.create_task(one(next_t))
        tasks.add(t)
        t.add_done_callback(tasks.discard)
        current = rate_at(next_t - start, rps, args.pattern)
        next_t += 1.0 / current
    if tasks:
        await asyncio.wait(tasks, timeout=TIMEOUT_S + 1)


def _proc_main(args, rps, q):
    out = []
    worker = _http_worker if args.mode == "http" else _redis_worker
    asyncio.run(worker(args, rps, out))
    q.put(out)


def summarise(samples, duration, target_rps):
    if not samples:
        return {"count": 0, "errors": 0, "rps_target": target_rps, "rps_achieved": 0.0,
                "p50_ms": None, "p90_ms": None, "p99_ms": None, "mean_ms": None}
    lat = np.array([s[0] for s in samples]) * 1000.0
    errors = sum(1 for s in samples if not s[1])
    return {
        "count": len(samples),
        "errors": errors,
        "rps_target": target_rps,
        "rps_achieved": round(len(samples) / duration, 2),
        "p50_ms": round(float(np.percentile(lat, 50)), 3),
        "p90_ms": round(float(np.percentile(lat, 90)), 3),
        "p99_ms": round(float(np.percentile(lat, 99)), 3),
        "mean_ms": round(float(lat.mean()), 3),
    }


def main(argv=None):
    p = argparse.ArgumentParser()
    p.add_argument("--mode", choices=["http", "redis"], required=True)
    p.add_argument("--url")
    p.add_argument("--host")
    p.add_argument("--port", type=int, default=6379)
    p.add_argument("--rps", type=float, required=True)
    p.add_argument("--duration", type=float, default=60)
    p.add_argument("--warmup", type=float, default=5, help="seconds of load not counted")
    p.add_argument("--procs", type=int, default=2)
    p.add_argument("--max-inflight", type=int, default=256)
    p.add_argument("--pattern", choices=["constant", "bursty"], default="constant")
    args = p.parse_args(argv)

    if args.mode == "http" and not args.url:
        p.error("--url is required for http")
    if args.mode == "redis" and not args.host:
        p.error("--host is required for redis")

    # warm-up pass so connection setup and cold caches don't land in the numbers
    if args.warmup > 0:
        warm = argparse.Namespace(**vars(args))
        warm.duration = args.warmup
        _run(warm)

    t_start = time.time()
    samples = _run(args)
    t_end = time.time()
    result = summarise(samples, args.duration, args.rps)
    # wall-clock times let the collector line the run up with Prometheus data
    result.update({"mode": args.mode, "pattern": args.pattern, "duration_s": args.duration,
                   "t_start": round(t_start, 3), "t_end": round(t_end, 3)})
    print("RESULT " + json.dumps(result), flush=True)
    return result


def _run(args):
    per_proc = args.rps / args.procs
    q = mp.Queue()
    procs = [mp.Process(target=_proc_main, args=(args, per_proc, q)) for _ in range(args.procs)]
    for pr in procs:
        pr.start()
    samples = []
    for _ in procs:
        samples.extend(q.get())
    for pr in procs:
        pr.join()
    return samples


if __name__ == "__main__":
    main(sys.argv[1:])
