"""Estimate the runtime cost of each decomposition (step 1d, DECISIONS 16).

For each endpoint and each decomposition (C0, C1, C2), count the calls a request to that
endpoint can make that cross a service boundary: each would become a remote call if the
decomposition were deployed. Weighted by the measured traffic, this gives the expected
remote calls per request. Results are saved to metric_result.

Limits: a call counts once however often it runs (a loop is one call), and every call the
request can reach is counted, whichever branch it takes (threats 12a, 13a).

Usage: python -m analysis.runtime data/project.db 2026-10-25-run1
"""
import sys
from collections import defaultdict

from analysis.graphs import controllers
from analysis.metrics import DECOMPOSITIONS, saved
from loader.db import connect

def calls_by_endpoint(con):
    """{endpoint: [(caller node, callee node)]}: the calls a request to each endpoint can make.

    A call counts for an endpoint when its calling method is in the endpoint's reach
    (DECISIONS 11). A controller's methods stand for the endpoint itself; any other method
    stands for its class.
    """ 
    parent = dict(con.execute("SELECT node_id, parent_class FROM node WHERE node_type = 'method'"))
    split = controllers(con)
    reach = defaultdict(set)
    for endpoint, method in con.execute(
            "SELECT endpoint, node_id FROM endpoint_reach WHERE unit_level = 'method'"):
        reach[endpoint].add(method)
    calls = con.execute("SELECT src_node, dst_node FROM edge_fact WHERE edge_type = 'calls'").fetchall()

    found = {}
    for endpoint, methods in reach.items():
        def node(x):
            c = parent.get(x, x)
            return endpoint if c in split else c
        found[endpoint] = [(node(a), node(b)) for a, b in calls if a in methods]
    return found


def remote_calls(membership, calls):
    """How many of these calls cross a service boundary."""
    return sum(1 for a, b in calls if membership[a] != membership[b])


def estimate_all(con, run_id):
    """Remote calls per endpoint and per request for C0, C1 and C2; saved and returned."""
    load = dict(con.execute(
        "SELECT endpoint, SUM(num_requests) FROM endpoint_load WHERE run_id = ? GROUP BY endpoint",
        (run_id,)))
    if not load:
        raise ValueError(f"no endpoint_load rows for run {run_id!r}")
    calls = calls_by_endpoint(con)
    per_endpoint = {}
    per_request = {}
    for d in DECOMPOSITIONS:
        membership = saved(con, d)
        per_endpoint[d] = {e: remote_calls(membership, calls.get(e, [])) for e in sorted(load)}
        per_request[d] = sum(load[e] * n for e, n in per_endpoint[d].items()) / sum(load.values())

    con.execute("DELETE FROM metric_result WHERE metric IN ('remote_calls', 'remote_calls_per_request')")
    rows = [(d, "remote_calls_per_request", "dynamic", v) for d, v in per_request.items()]
    rows += [(d, "remote_calls", e, n) for d in DECOMPOSITIONS for e, n in per_endpoint[d].items()]
    con.executemany(
        "INSERT INTO metric_result (decomp_id, metric, scope, cluster_id, value) "
        "VALUES (?, ?, ?, NULL, ?)", rows)
    con.commit()
    return per_endpoint, per_request

def main(db_path, run_id):
    con = connect(db_path)
    per_endpoint, per_request = estimate_all(con, run_id)
    stats = {e: (n, p50, p95) for e, n, p50, p95 in con.execute(
        "SELECT endpoint, SUM(num_requests), MAX(p50_ms), MAX(p95_ms) FROM endpoint_load "
        "WHERE run_id = ? GROUP BY endpoint", (run_id,))}
    names = dict(con.execute("SELECT node_id, name FROM node WHERE node_type = 'endpoint'"))

    print(f"\n{'endpoint':<52}{'requests':>9}{'p50 ms':>8}{'p95 ms':>8}   remote calls: C0  C1  C2")
    for e in sorted(stats, key=lambda e: names[e]):
        n, p50, p95 = stats[e]
        counts = "".join(f"{per_endpoint[d][e]:>4}" for d in DECOMPOSITIONS)
        print(f"{names[e]:<52}{n:>9}{p50:>8.1f}{p95:>8.1f}                {counts}")
    print("\nExpected remote calls per request (traffic-weighted): "
          + ", ".join(f"{d} {per_request[d]:.2f}" for d in DECOMPOSITIONS))


if __name__ == "__main__":
    main(*sys.argv[1:3])
    