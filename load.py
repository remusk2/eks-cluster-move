#!/usr/bin/env python3
"""Steady-rate load generator for the demo.

Records status codes, which cluster served each request, and latency
percentiles, so a weight change can be checked from the client side.
"""
import argparse
import collections
import json
import statistics
import threading
import time
import urllib.error
import urllib.request


def one_request(url, timeout):
    start = time.perf_counter()
    try:
        with urllib.request.urlopen(url, timeout=timeout) as r:
            body = r.read().decode("utf-8", "replace")
            code = r.status
    except urllib.error.HTTPError as e:
        body = ""
        code = e.code
    except Exception as e:
        body = ""
        code = type(e).__name__
    ms = (time.perf_counter() - start) * 1000.0
    cluster = ""
    for part in body.split():
        if part.startswith("cluster="):
            cluster = part.split("=", 1)[1]
    if not cluster and body:
        cluster = body.split()[0]
    return code, cluster, ms


def worker(url, rate_per_worker, duration, timeout, stop, out):
    interval = 1.0 / rate_per_worker if rate_per_worker > 0 else 0
    next_at = time.perf_counter()
    while not stop.is_set() and time.perf_counter() < duration:
        code, cluster, ms = one_request(url, timeout)
        out.append((code, cluster, ms))
        next_at += interval
        delay = next_at - time.perf_counter()
        if delay > 0:
            time.sleep(delay)


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--url", default="http://localhost:8080/")
    p.add_argument("--path", default="/", help="path appended to --url, e.g. /slow?ms=1500")
    p.add_argument("--rps", type=int, default=50, help="total requests per second")
    p.add_argument("--seconds", type=int, default=10)
    p.add_argument("--workers", type=int, default=10)
    p.add_argument("--timeout", type=float, default=10.0)
    p.add_argument("--json", action="store_true", help="print a JSON summary")
    args = p.parse_args()

    target = args.url.rstrip("/") + args.path
    per_worker = max(1, args.rps // args.workers)
    duration = time.perf_counter() + args.seconds
    stop = threading.Event()
    results = []
    lock = threading.Lock()

    def run():
        local = []
        worker(target, per_worker, duration, args.timeout, stop, local)
        with lock:
            results.extend(local)

    threads = [threading.Thread(target=run) for _ in range(args.workers)]
    started = time.perf_counter()
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    elapsed = time.perf_counter() - started

    codes = collections.Counter(str(c) for c, _, _ in results)
    clusters = collections.Counter(c or "unknown" for _, c, _ in results)
    lat = sorted(ms for _, _, ms in results)
    total = len(results)

    def pct(q):
        if not lat:
            return 0.0
        i = min(len(lat) - 1, int(round(q * (len(lat) - 1))))
        return round(lat[i], 1)

    ok = sum(v for k, v in codes.items() if k.startswith("2"))
    summary = {
        "requests": total,
        "ok_2xx": ok,
        "errors": total - ok,
        "codes": dict(codes),
        "clusters": dict(clusters),
        "cluster_pct": {k: round(100.0 * v / total, 1) for k, v in clusters.items()} if total else {},
        "latency_ms": {"p50": pct(0.50), "p95": pct(0.95), "p99": pct(0.99),
                       "max": round(lat[-1], 1) if lat else 0.0},
        "elapsed_s": round(elapsed, 2),
    }

    if args.json:
        print(json.dumps(summary, indent=2))
        return

    print("requests=%d ok=%d errors=%d  elapsed=%.1fs"
          % (total, ok, total - ok, elapsed))
    print("codes=%s" % dict(codes))
    print("clusters=%s" % {k: "%d (%.1f%%)" % (v, 100.0 * v / total) for k, v in clusters.items()} if total else "clusters={}")
    print("latency p50=%sms p95=%sms p99=%sms max=%sms"
          % (summary["latency_ms"]["p50"], summary["latency_ms"]["p95"],
             summary["latency_ms"]["p99"], summary["latency_ms"]["max"]))


if __name__ == "__main__":
    main()
