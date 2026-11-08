"""Measure the cost of one remote call: a real HTTP call on this machine (step 1d, DECISIONS 40).

Times many calls, one after another, from this script to a running service over localhost,
reusing one connection, as a service's HTTP client would. The default target is the vets
service's /actuator/info, which does no work and returns an empty JSON object, so the time is
what a call adds when code that ran in-process runs in another service: the HTTP round trip
and the framework's dispatch, not the work the callee would do anyway. GET /vets, a real
endpoint with a JSON body, can be timed alongside for comparison (--also /vets).

Run from the repository root, with the vets service up as in the load-test run (port 8083):
    python -m load.remote_call_cost data/dynamic/2026-11-08-remote-call

Writes summary.json (the statistics; runtime estimates use the median) and samples.csv (every
timed call, in milliseconds) to the folder given.
"""
import argparse
import csv
import http.client
import json
import platform
import statistics
import time
from datetime import datetime
from pathlib import Path
from urllib.parse import urlsplit

DEFAULT_URL = "http://localhost:8083"
DEFAULT_PATH = "/actuator/info"


def time_calls(base_url, path, n, warmup):
    """Milliseconds for each of n calls to path, after warmup calls that are not kept."""
    url = urlsplit(base_url)   
    con = http.client.HTTPConnection(url.hostname, url.port, timeout=10)
    samples = []
    try:
        for i in range(warmup + n):
            start = time.perf_counter_ns()
            con.request("GET", path, headers={"Accept": "application/json"})
            response = con.getresponse()
            response.read()                  # the whole body, as a client would
            elapsed = (time.perf_counter_ns() - start) / 1e6
            if response.status != 200:
                raise RuntimeError(f"GET {path} returned {response.status}")
            if i >= warmup:
                samples.append(elapsed)
    finally:
        con.close()
    return samples


def summarize(samples):
    ordered = sorted(samples)
    def pct(q):
        return ordered[min(len(ordered) - 1, int(q * len(ordered)))]
    return {"n": len(samples), "median_ms": statistics.median(samples), "mean_ms": statistics.fmean(samples),
            "p95_ms": pct(0.95), "p99_ms": pct(0.99), "min_ms": ordered[0], "max_ms": ordered[-1]}


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("out", help="folder for summary.json and samples.csv")
    parser.add_argument("--url", default=DEFAULT_URL)
    parser.add_argument("--path", default=DEFAULT_PATH)
    parser.add_argument("--also", action="append", default=[], help="another path to time for comparison")
    parser.add_argument("-n", type=int, default=2000)
    parser.add_argument("--warmup", type=int, default=200)
    args = parser.parse_args()

    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    summary = {"measured_at": datetime.now().isoformat(timespec="seconds"),
               "machine": platform.platform(), "url": args.url, "warmup": args.warmup,
               "call": args.path, "results": {}}
    rows = []
    for path in [args.path] + args.also:
        samples = time_calls(args.url, path, args.n, args.warmup)
        summary["results"][path] = summarize(samples)
        rows += [(path, i, f"{s:.4f}") for i, s in enumerate(samples)]
        r = summary["results"][path]
        print(f"GET {path}: median {r['median_ms']:.3f} ms, mean {r['mean_ms']:.3f}, "
              f"p95 {r['p95_ms']:.3f}, p99 {r['p99_ms']:.3f} (n = {r['n']})")
    summary["call_ms"] = summary["results"][args.path]["median_ms"]

    (out / "summary.json").write_text(json.dumps(summary, indent=2), encoding="utf-8")
    with open(out / "samples.csv", "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["path", "call", "ms"])
        w.writerows(rows)
    print(f"Cost of one remote call (median of GET {args.path}): {summary['call_ms']:.3f} ms -> {out}")


if __name__ == "__main__":
    main()