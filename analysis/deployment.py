"""Compare a deployed decomposition with its estimate (RQ2; DECISIONS 65; report §13.2, §18).

For each endpoint, from the access logs of the runs (the measured window only, decision 54):

    remote calls     counted (the static count saved in the database, analysis.runtime) against
                     measured: the calls between services that carry the request's ID
    added latency    measured: the decomposition's p95 minus the baseline's p95, each the mean over
                     the runs; estimated: (its counted remote calls - the baseline's) x the cost of
                     one call (decision 61), with the cost fixed before (0.473 ms) and, as a
                     diagnostic, the cost measured between containers

A call between services is a log line of a call that arrived with another request's ID: in C3 a
POST /internal/..., in the baseline pathfinder's GET /paths. One that arrived with no ID was made
after the response, behind a queue (decision 59).

Usage, from the repository root:
    python -m analysis.deployment data/cargo.db C3 <cost.json> <cost-docker.json> \\
        --baseline data/dynamic/<date>-cargo-c0-docker-run1 ... --deployed data/dynamic/<date>-cargo-c3-docker-run1 ...
"""
import argparse
import json
import math
import re
import statistics
from collections import Counter, defaultdict
from datetime import datetime
from pathlib import Path

from loader.db import connect
from loader.load_dynamic import ACCESS, percentile, run_window

INTERNAL = "/internal/{cls}/{method}"


def endpoint_names(con):
    """{(HTTP method, template): endpoint node} over every service's endpoints."""
    found = {}
    for node, name in con.execute("SELECT node_id, name FROM node WHERE node_type = 'endpoint'"):
        method, template = name.split(" ", 1)
        found[method, template] = node
    return found


def read_run(run, names):
    """{endpoint: [(ms, remote calls during the request)]} and the calls made behind a queue."""
    start, end = run_window(run)
    requests, calls, behind = {}, Counter(), 0
    for log in sorted(Path(run).glob("access-*.log")):
        for line in log.read_text(encoding="utf-8").splitlines():
            fields = ACCESS.match(line)
            if not fields:
                continue
            when, method, target, status, micros, template, rid, came_with = fields.groups()
            if not start <= datetime.strptime(when, "%d/%b/%Y:%H:%M:%S %z").timestamp() <= end:
                continue
            between = template == INTERNAL or came_with not in (None, "-")
            if between:
                if came_with in (None, "-"):
                    behind += 1
                else:
                    calls[came_with] += 1
                continue
            endpoint = names.get((method, template)) or names.get(("ANY", template))
            if endpoint and rid:
                requests[rid] = (endpoint, int(micros) / 1000)
    by_endpoint = defaultdict(list)
    for rid, (endpoint, ms) in requests.items():
        by_endpoint[endpoint].append((ms, calls[rid]))
    return by_endpoint, behind, len(requests)


def summarize(runs, names):
    """{endpoint: {n, p95 [per run], measured calls per request}} over runs, and behind-queue calls per request."""
    per = defaultdict(lambda: {"n": 0, "p95": [], "calls": 0})
    behind = total = 0
    for run in runs:
        by_endpoint, b, n = read_run(run, names)
        behind, total = behind + b, total + n
        for endpoint, rows in by_endpoint.items():
            per[endpoint]["n"] += len(rows)
            per[endpoint]["p95"].append(percentile([ms for ms, _ in rows], 95))
            per[endpoint]["calls"] += sum(c for _, c in rows)
    for e in per.values():
        e["measured"] = e["calls"] / e["n"]
    return per, behind / total


def ranks(values):
    order = sorted(range(len(values)), key=lambda i: values[i])
    found = [0.0] * len(values)
    i = 0
    while i < len(order):
        j = i
        while j + 1 < len(order) and values[order[j + 1]] == values[order[i]]:
            j += 1
        for k in range(i, j + 1):
            found[order[k]] = (i + j) / 2 + 1
        i = j + 1
    return found


def spearman(a, b):
    ra, rb = ranks(a), ranks(b)
    ma, mb = statistics.mean(ra), statistics.mean(rb)
    num = sum((x - ma) * (y - mb) for x, y in zip(ra, rb))
    den = math.sqrt(sum((x - ma) ** 2 for x in ra) * sum((y - mb) ** 2 for y in rb))
    return num / den if den else float("nan")


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("db")
    parser.add_argument("decomposition")
    parser.add_argument("cost")
    parser.add_argument("cost_docker")
    parser.add_argument("--baseline", nargs="+", required=True)
    parser.add_argument("--deployed", nargs="+", required=True)
    args = parser.parse_args()

    con = connect(args.db)
    names = endpoint_names(con)
    label = dict(con.execute("SELECT node_id, name FROM node WHERE node_type = 'endpoint'"))
    counted = defaultdict(dict)
    for d, e, v in con.execute("SELECT decomp_id, scope, value FROM metric_result WHERE metric = 'remote_calls'"):
        counted[d][e] = v
    background = dict(con.execute("SELECT decomp_id, value FROM metric_result WHERE metric = 'background_remote_calls_per_request'"))
    cost = json.loads(Path(args.cost).read_text())["call_ms"]
    cost_docker = json.loads(Path(args.cost_docker).read_text())["call_ms"]
    d = args.decomposition

    base, base_behind = summarize(args.baseline, names)
    dep, dep_behind = summarize(args.deployed, names)
    endpoints = sorted(set(base) & set(dep) & set(counted[d]), key=lambda e: label[e].split(" ", 1)[1])

    rows = []
    for e in endpoints:
        c0, c3 = counted["C0"].get(e, 0), counted[d][e]
        m0, m3 = base[e]["measured"], dep[e]["measured"]
        p0, p3 = statistics.mean(base[e]["p95"]), statistics.mean(dep[e]["p95"])
        rows.append({"endpoint": label[e], "n": base[e]["n"] + dep[e]["n"], "counted": c3 - c0, "measured": m3 - m0,
                     "c3": c3, "m3": m3, "p0": p0, "p3": p3, "p0r": base[e]["p95"], "p3r": dep[e]["p95"],
                     "added": p3 - p0, "est": (c3 - c0) * cost, "est_docker": (c3 - c0) * cost_docker,
                     "est_measured": (m3 - m0) * cost_docker})
    weight = lambda key: sum(r["n"] * r[key] for r in rows) / sum(r["n"] for r in rows)

    print(f"## Remote calls per request, {d} beyond C0 (counted against measured)\n")
    print("| Endpoint | Requests | Counted | Measured |\n|---|---|---|---|")
    for r in rows:
        print(f"| `{r['endpoint']}` | {r['n']} | {r['counted']:.0f} | {r['measured']:.2f} |")
    print(f"| **Per request, traffic-weighted** | | **{weight('counted'):.2f}** | **{weight('measured'):.2f}** |")
    print(f"\nBehind a queue, per request: counted {background.get(d, 0) - background.get('C0', 0):.2f}, "
          f"measured {dep_behind - base_behind:.2f}.")
    print(f"Rank correlation (Spearman), counted against measured, over {len(rows)} endpoints: "
          f"{spearman([r['counted'] for r in rows], [r['measured'] for r in rows]):.2f}\n")

    print(f"## Added latency, p95 (ms): {d} minus C0, mean of {len(args.deployed)} and {len(args.baseline)} runs\n")
    print(f"| Endpoint | C0 p95 (runs) | {d} p95 (runs) | Measured added | Estimated ({cost:.3f} ms) | "
          f"Estimated ({cost_docker:.3f} ms) | Measured calls x {cost_docker:.3f} ms |\n|---|---|---|---|---|---|---|")
    fmt = lambda v: "/".join(f"{x:.0f}" for x in v)
    for r in rows:
        print(f"| `{r['endpoint']}` | {r['p0']:.1f} ({fmt(r['p0r'])}) | {r['p3']:.1f} ({fmt(r['p3r'])}) | "
              f"{r['added']:+.1f} | {r['est']:+.2f} | {r['est_docker']:+.2f} | {r['est_measured']:+.2f} |")
    print(f"| **Traffic-weighted** | {weight('p0'):.1f} | {weight('p3'):.1f} | **{weight('added'):+.1f}** | "
          f"**{weight('est'):+.2f}** | {weight('est_docker'):+.2f} | {weight('est_measured'):+.2f} |")
    print(f"\nRank correlation (Spearman), estimated against measured added latency: "
          f"{spearman([r['est'] for r in rows], [r['added'] for r in rows]):.2f}")
    errors = [r["added"] - r["est"] for r in rows]
    print(f"Error per endpoint (measured - estimated, ms): median {statistics.median(errors):+.1f}, "
          f"range {min(errors):+.1f} to {max(errors):+.1f}")


if __name__ == "__main__":
    main()
