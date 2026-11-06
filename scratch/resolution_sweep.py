"""Resolution sweep: Leiden at one resolution, scored like the pilot results table.

Set RESOLUTION below, or pass it on the command line:
    python -m scratch.resolution_sweep          (uses RESOLUTION)
    python -m scratch.resolution_sweep 0.75     (overrides it)
Prints only; nothing is saved.
"""
import sys

from analysis.cluster import cluster, extends_pairs, membership
from analysis.graphs import dynamic_graph, static_graph
from analysis.metrics import icp, jaccard, sm, sm_parts, split_controllers
from analysis.runtime import calls_by_endpoint, remote_calls
from loader.db import connect

RESOLUTION = 0.5
RUN = "2026-10-25-run1"

resolution = float(sys.argv[1]) if len(sys.argv) > 1 else RESOLUTION
con = connect("data/project.db")
static, dynamic = static_graph(con), dynamic_graph(con, RUN)
extends = extends_pairs(con)
load = dict(con.execute("SELECT endpoint, SUM(num_requests) FROM endpoint_load "
                        "WHERE run_id = ? GROUP BY endpoint", (RUN,)))
calls = calls_by_endpoint(con)
names = dict(con.execute("SELECT node_id, name FROM node"))

found = {}
for label, graph in (("C1 (built from code structure)", static), ("C2 (built from traffic)", dynamic)):
    m = membership(cluster(*graph, extends, resolution=resolution)[0])
    found[label] = m
    remote = {e: remote_calls(m, calls.get(e, [])) for e in load}
    per_request = sum(load[e] * remote[e] for e in load) / sum(load.values())
    split = [names[c] for c in split_controllers(con, m)] or ["none"]
    print(f"\n{label} at resolution {resolution}: {len(set(m.values()))} services")
    print(f"  measured against code:     SM {sm(m, static[1]):.3f}   ICP {icp(m, static[1]):.3f}")
    print(f"  measured against traffic:  SM {sm(m, dynamic[1]):.3f}   ICP {icp(m, dynamic[1]):.3f}")
    for label2, edges in (("code", static[1]), ("traffic", dynamic[1])):
        coh, cop = sm_parts(m, edges)
        print(f"  SM parts, {label2 + ':':<9} cohesion {coh:.3f}   coupling {cop:.3f}")
    print(f"  remote calls per request {per_request:.2f}   "
          f"endpoints with remote calls {sum(1 for n in remote.values() if n)} of {len(load)}   "
          f"controllers split: {', '.join(split)}")
    for k in sorted(set(m.values())):
        print("   ", ", ".join(names[n] for n in sorted(m) if m[n] == k))

c1, c2 = found.values()
print(f"\nJaccard C1-C2 at resolution {resolution}: {jaccard(c1, c2):.3f}")
