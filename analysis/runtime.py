"""Estimate the runtime cost of each decomposition (step 1d, DECISIONS 16, 32).

For each endpoint and each decomposition (C0, C1, C2, C3), count the calls a request to that
endpoint can make that cross a service boundary: each would become a remote call if the
decomposition were deployed. Weighted by the measured traffic, this gives the expected
remote calls per request. Results are saved to metric_result.

For each endpoint, the estimate adds its remote calls times the cost of one remote call to its
measured p95; the figure for a decomposition is the average of these per-endpoint estimates,
weighted by each endpoint’s share of the traffic.

Calls to a data object's method (an entity or a class it extends) and constructor calls stay
in-process whatever the boundaries, so they are never remote (DECISIONS 45).

Limits: a call counts once however often it runs (a loop is one call); every call the
request can reach is counted, whichever branch it takes (threats 12a, 13a); and calls are
assumed to run one after another, as they do in PetClinic (threat 19a).

Usage: python -m analysis.runtime data/project.db 2026-10-25-run1 [data/dynamic/<date>-remote-call/summary.json]
"""
import json
import sys
from collections import defaultdict

from analysis.graphs import controllers, data_objects, methods, owners, stays_local
from analysis.metrics import present, save_results, saved
from loader.db import connect


# The provenance the loader gives a call that reaches an implementation of an interface call.
IMPLEMENTATION = "DECISIONS 25"


def signature(method):
    """A method's name and parameters, without its class: find(TrackingId)."""
    return method.partition("::")[2]


def calls_by_endpoint(con, background=False):
    """{endpoint: [(caller node, callee node)]}: the calls a request to each endpoint can make
    before its response, or, with background=True, the calls behind a queue that it starts,
    which run after the response (DECISIONS 32, 59).

    A call counts for an endpoint when its calling method is in the endpoint's reach
    (DECISIONS 11). Each end is turned into a graph node: a method of the endpoint's own
    controller stands for the endpoint itself; a method of another controller, reached over
    HTTP, for that controller's endpoint that runs it (DECISIONS 57); any other method for its
    class. A call that stays in-process whatever the boundaries (a data object's method, a
    constructor) is left out (DECISIONS 45), and a call through an interface counts once, at
    its implementation (DECISIONS 58).
    """
    parent = methods(con)
    split = controllers(con)
    owner = owners(con)
    data = data_objects(con)
    reach = defaultdict(set)      # endpoint -> the methods its request can run
    for endpoint, method in con.execute(
            "SELECT endpoint, node_id FROM endpoint_reach WHERE unit_level = 'method' AND background = ?",
            (int(background),)):
        reach[endpoint].add(method)
    # A message through a queue is not waited for (DECISIONS 33, 49), so it is not a remote call here.
    rows = con.execute("SELECT src_node, dst_node, provenance FROM edge_fact "
                       "WHERE edge_type = 'calls' AND measure <> 'via_queue'").fetchall()
    # A call through an interface is one call, and it runs the implementation: when the extractor
    # found one (DECISIONS 25), the interface's own target is not counted again (DECISIONS 58).
    through = {(a, signature(b)) for a, b, rule in rows if rule.startswith(IMPLEMENTATION)}
    calls = [(a, b) for a, b, rule in rows
             if not stays_local(b, parent, data)
             and (rule.startswith(IMPLEMENTATION) or (a, signature(b)) not in through)]

    def node(x, endpoint):
        c = parent.get(x, x)
        if c not in split:
            return c
        return endpoint if endpoint in split[c] else (owner.get(x) or split[c])[0]   # the first, if several

    return {endpoint: [(node(a, endpoint), node(b, endpoint)) for a, b in calls if a in run]
            for endpoint, run in reach.items()}


def remote_calls(membership, calls):
    """How many of these calls cross a service boundary."""
    return sum(1 for a, b in calls if membership[a] != membership[b])


def run_stats(con, run_id):
    """{endpoint: (requests, p50 ms, p95 ms)} for one load-test run."""
    stats = {e: (n, p50, p95) for e, n, p50, p95 in con.execute(
        "SELECT endpoint, SUM(num_requests), MAX(p50_ms), MAX(p95_ms) FROM endpoint_load "
        "WHERE run_id = ? GROUP BY endpoint", (run_id,))}
    if not stats:
        raise ValueError(f"no endpoint_load rows for run {run_id!r}")
    return stats


def weighted(load, value):
    """The average of value over the endpoints, each weighted by its requests in load."""
    return sum(load[e] * value[e] for e in load) / sum(load.values())


def estimate_all(con, run_id):
    """Remote calls per endpoint and per request for each saved decomposition; saved and returned."""
    load = {e: s[0] for e, s in run_stats(con, run_id).items()}
    calls, behind = calls_by_endpoint(con), calls_by_endpoint(con, background=True)
    per_endpoint, background = {}, {}
    for d in present(con):
        membership = saved(con, d)
        per_endpoint[d] = {e: remote_calls(membership, calls.get(e, [])) for e in sorted(load)}
        background[d] = {e: remote_calls(membership, behind.get(e, [])) for e in sorted(load)}
    # A busy endpoint counts for more: the average over all requests in the run.
    per_request = {d: weighted(load, counts) for d, counts in per_endpoint.items()}
    rows = [(d, "remote_calls_per_request", "dynamic", v) for d, v in per_request.items()]
    rows += [(d, "remote_calls", e, n) for d in per_endpoint for e, n in per_endpoint[d].items()]
    # Calls behind a queue add load, not latency, so they are kept apart (DECISIONS 59).
    rows += [(d, "background_remote_calls_per_request", "dynamic", weighted(load, counts))
             for d, counts in background.items()]
    rows += [(d, "background_remote_calls", e, n) for d in background for e, n in background[d].items()]
    save_results(con, ("remote_calls", "remote_calls_per_request",
                       "background_remote_calls", "background_remote_calls_per_request"), rows)
    return per_endpoint, per_request


def estimated_p95(load, p95, remote, call_ms):
    """Traffic-weighted average of each endpoint's p95 plus its remote calls times call_ms.

    load, p95 and remote are keyed by endpoint: requests, measured p95 (ms), remote calls.
    """
    return weighted(load, {e: p95[e] + remote[e] * call_ms for e in load})


def estimate_latency(con, run_id, call_ms):
    """Estimated p95 latency (ms) for each decomposition counted by estimate_all; saved and returned."""
    stats = run_stats(con, run_id)
    load, p95 = {e: s[0] for e, s in stats.items()}, {e: s[2] for e, s in stats.items()}
    remote = defaultdict(dict)
    for d, e, n in con.execute("SELECT decomp_id, scope, value FROM metric_result WHERE metric = 'remote_calls'"):
        remote[d][e] = n
    if not remote:
        raise ValueError("count the remote calls first (estimate_all)")
    estimate = {d: estimated_p95(load, p95, remote[d], call_ms) for d in remote}
    save_results(con, ("estimated_p95_ms",), [(d, "estimated_p95_ms", "dynamic", v) for d, v in estimate.items()])
    return estimate


def main(db_path, run_id, cost_file=None):
    con = connect(db_path)
    per_endpoint, per_request = estimate_all(con, run_id)
    stats = run_stats(con, run_id)
    names = dict(con.execute("SELECT node_id, name FROM node WHERE node_type = 'endpoint'"))

    heads = "".join(f"{d:>4}" for d in per_endpoint)
    print(f"\n{'endpoint':<52}{'requests':>9}{'p50 ms':>8}{'p95 ms':>8}   remote calls: {heads}")
    for e in sorted(stats, key=lambda e: names[e]):
        n, p50, p95 = stats[e]
        counts = "".join(f"{per_endpoint[d][e]:>4}" for d in per_endpoint)
        print(f"{names[e]:<52}{n:>9}{p50:>8.1f}{p95:>8.1f}                {counts}")
    print("\nExpected remote calls per request (traffic-weighted): "
          + ", ".join(f"{d} {v:.2f}" for d, v in per_request.items()))
    behind = dict(con.execute("SELECT decomp_id, value FROM metric_result "
                              "WHERE metric = 'background_remote_calls_per_request'"))
    if any(behind.values()):
        print("Behind a queue, after the response (not in the estimate; DECISIONS 59): "
              + ", ".join(f"{d} {behind[d]:.2f}" for d in per_request))
    if cost_file:
        call_ms = json.loads(open(cost_file, encoding="utf-8").read())["call_ms"]
        estimate = estimate_latency(con, run_id, call_ms)
        print(f"Estimated p95, traffic-weighted, with one remote call = {call_ms:.3f} ms: "
              + ", ".join(f"{d} {v:.1f} ms" for d, v in estimate.items()))


if __name__ == "__main__":
    main(*sys.argv[1:4])
