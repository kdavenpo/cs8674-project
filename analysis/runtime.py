"""Estimate the runtime cost of each decomposition (step 1d, DECISIONS 16, 32).

For each endpoint and each decomposition (C0, C1, C2, C3), count the calls a request to that
endpoint can make that cross a service boundary: each would become a remote call if the
decomposition were deployed. Weighted by the measured traffic, this gives the expected
remote calls per request. Results are saved to metric_result.

With the cost of one remote call (measured by load/remote_call_cost.py; DECISIONS 40), the
eestimated p95 latency of each decomposition is the traffic-weighted average over endpoints of 
the endpoint's measured p95 plus its remote calls times that cost. 

Limits: a call counts once however often it runs (a loop is one call); every call the
request can reach is counted, whichever branch it takes (threats 12a, 13a); and calls are
assumed to run one after another, as they do in PetClinic (threat 19a).

Usage: python -m analysis.runtime data/project.db 2026-10-25-run1 [data/dynamic/<date>-remote-call/summary.json]
"""
import json
import sys
from collections import defaultdict

from analysis.graphs import controllers, methods
from analysis.metrics import present, saved
from loader.db import connect


def calls_by_endpoint(con):
    """{endpoint: [(caller node, callee node)]}: the calls a request to each endpoint can make.

    A call counts for an endpoint when its calling method is in the endpoint's reach
    (DECISIONS 11). Each end is turned into a graph node: a controller's method stands for
    the endpoint itself, any other method for its class.
    """
    parent = methods(con)
    split = controllers(con)
    reach = defaultdict(set)      # endpoint -> the methods its request can run
    for endpoint, method in con.execute(
            "SELECT endpoint, node_id FROM endpoint_reach WHERE unit_level = 'method'"):
        reach[endpoint].add(method)
    calls = con.execute("SELECT src_node, dst_node FROM edge_fact WHERE edge_type = 'calls'").fetchall()

    def node(x, endpoint):
        c = parent.get(x, x)
        return endpoint if c in split else c

    return {endpoint: [(node(a, endpoint), node(b, endpoint)) for a, b in calls if a in run]
            for endpoint, run in reach.items()}


def remote_calls(membership, calls):
    """How many of these calls cross a service boundary."""
    return sum(1 for a, b in calls if membership[a] != membership[b])


def estimate_all(con, run_id):
    """Remote calls per endpoint and per request for C0, C1 and C2 (and C3 if built); 
    saved and returned.
    """
    load = dict(con.execute(
        "SELECT endpoint, SUM(num_requests) FROM endpoint_load WHERE run_id = ? GROUP BY endpoint",
        (run_id,)))
    if not load:
        raise ValueError(f"no endpoint_load rows for run {run_id!r}")
    calls = calls_by_endpoint(con)
    per_endpoint = {}
    per_request = {}
    for d in present(con):
        membership = saved(con, d)
        per_endpoint[d] = {e: remote_calls(membership, calls.get(e, [])) for e in sorted(load)}
        # A busy endpoint counts for more: the average over all requests in the run.
        per_request[d] = sum(load[e] * n for e, n in per_endpoint[d].items()) / sum(load.values())

    # Replace only this step's rows; step 1c's stay.
    con.execute("DELETE FROM metric_result WHERE metric IN ('remote_calls', 'remote_calls_per_request')")
    rows = [(d, "remote_calls_per_request", "dynamic", v) for d, v in per_request.items()]
    rows += [(d, "remote_calls", e, n) for d in per_endpoint for e, n in per_endpoint[d].items()]
    con.executemany(
        "INSERT INTO metric_result (decomp_id, metric, scope, cluster_id, value) "
        "VALUES (?, ?, ?, NULL, ?)", rows)
    con.commit()
    return per_endpoint, per_request


def estimated_p95(load, p95, remote, call_ms):
    """Traffic-weighted average of each endpoint's p95 plus its remote calls times call_ms.

    load, p95 and remote are keyed by endpoint: requests, measured p95 (ms), remote calls.
    """
    return sum(load[e] * (p95[e] + remote[e] * call_ms) for e in load) / sum(load.values())


def estimate_latency(con, run_id, call_ms):
    """Estimated p95 latency (ms) for each decomposition scored by estimate_all; saved and returned."""
    load, p95 = {}, {}
    for e, n, q in con.execute("SELECT endpoint, SUM(num_requests), MAX(p95_ms) FROM endpoint_load "
                               "WHERE run_id = ? GROUP BY endpoint", (run_id,)):
        load[e], p95[e] = n, q
    remote = {}
    for d, e, n in con.execute("SELECT decomp_id, scope, value FROM metric_result WHERE metric = 'remote_calls'"):
        remote.setdefault(d, {})[e] = n
    if not remote:
        raise ValueError("count the remote calls first (estimate_all)")
    estimate = {d: estimated_p95(load, p95, remote[d], call_ms) for d in remote}
    con.execute("DELETE FROM metric_result WHERE metric = 'estimated_p95_ms'")
    con.executemany("INSERT INTO metric_result (decomp_id, metric, scope, cluster_id, value) "
                    "VALUES (?, 'estimated_p95_ms', 'dynamic', NULL, ?)", estimate.items())
    con.commit()
    return estimate


def main(db_path, run_id, cost_file=None):
    con = connect(db_path)
    per_endpoint, per_request = estimate_all(con, run_id)
    stats = {e: (n, p50, p95) for e, n, p50, p95 in con.execute(
        "SELECT endpoint, SUM(num_requests), MAX(p50_ms), MAX(p95_ms) FROM endpoint_load "
        "WHERE run_id = ? GROUP BY endpoint", (run_id,))}
    names = dict(con.execute("SELECT node_id, name FROM node WHERE node_type = 'endpoint'"))

    heads = "".join(f"{d:>4}" for d in per_endpoint)
    print(f"\n{'endpoint':<52}{'requests':>9}{'p50 ms':>8}{'p95 ms':>8}   remote calls: {heads}")
    for e in sorted(stats, key=lambda e: names[e]):
        n, p50, p95 = stats[e]
        counts = "".join(f"{per_endpoint[d][e]:>4}" for d in per_endpoint)
        print(f"{names[e]:<52}{n:>9}{p50:>8.1f}{p95:>8.1f}                {counts}")
    print("\nExpected remote calls per request (traffic-weighted): "
          + ", ".join(f"{d} {per_request[d]:.2f}" for d in per_request))
    if cost_file:
        call_ms = json.loads(open(cost_file, encoding="utf-8").read())["call_ms"]
        estimate = estimate_latency(con, run_id, call_ms)
        print(f"Estimated p95, traffic-weighted, with one remote call = {call_ms:.3f} ms: "
              + ", ".join(f"{d} {v:.1f} ms" for d, v in estimate.items()))
        

if __name__ == "__main__":
    main(*sys.argv[1:4])
