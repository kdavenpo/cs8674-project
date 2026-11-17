"""Resolution sweep: Leiden at one resolution, scored like the pilot results table.

Set RESOLUTION below, or pass it on the command line, with the database and run (the pilot's by default):
    python -m scratch.resolution_sweep          (uses RESOLUTION)
    python -m scratch.resolution_sweep 0.75     (overrides it)
    python -m scratch.resolution_sweep 0.75 data/cargo.db 2026-11-16-cargo-run1
Prints only; nothing is saved.
"""
import sys

from analysis.cluster import cluster, extends_pairs, membership
from analysis.graphs import dynamic_graph, labels, reached, static_graph
from analysis.metrics import icp, jaccard, sm_parts, split_controllers, within
from analysis.runtime import calls_by_endpoint, remote_calls, weighted
from loader.db import connect

RESOLUTION = 0.5
DB, RUN = "data/project.db", "2026-10-25-run1"

resolution = float(sys.argv[1]) if len(sys.argv) > 1 else RESOLUTION
if len(sys.argv) > 3:
    DB, RUN = sys.argv[2:4]
con = connect(DB)
static, dynamic = static_graph(con), dynamic_graph(con, RUN)
extends = extends_pairs(con)
load = dict(con.execute("SELECT endpoint, SUM(num_requests) FROM endpoint_load "
                        "WHERE run_id = ? GROUP BY endpoint", (RUN,)))
calls = calls_by_endpoint(con)
name_of = labels(con)
keep = set(reached(con, RUN))            # scores over the nodes the run reached (DECISIONS 56)
scored = {"code": within(keep, {}, static[1])[1], "traffic": dynamic[1]}

found = {}
for label, graph in (("C1 (built from code structure)", static), ("C2 (built from traffic)", dynamic)):
    m = membership(cluster(*graph, extends, resolution=resolution)[0])
    part = found[label] = within(keep, m)
    remote = {e: remote_calls(m, calls.get(e, [])) for e in load}
    print(f"\n{label} at resolution {resolution}: {len(set(part.values()))} services with a node the run reached"
          f" ({len(set(m.values()))} in all)")
    for scope, edges in scored.items():
        cohesion, coupling = sm_parts(part, edges)
        print(f"  measured against {scope + ':':<9} SM {cohesion - coupling:.3f}   ICP {icp(part, edges):.3f}"
              f"   (cohesion {cohesion:.3f}, coupling {coupling:.3f})")
    print(f"  remote calls per request {weighted(load, remote):.2f}   "
          f"endpoints with remote calls {sum(1 for n in remote.values() if n)} of {len(load)}   "
          f"controllers split: {', '.join(c.rsplit('.', 1)[-1] for c in split_controllers(con, m)) or 'none'}")
    for k in sorted(set(m.values())):
        print("   ", ", ".join(name_of[n] for n in sorted(m) if m[n] == k))

c1, c2 = found.values()
print(f"\nJaccard C1-C2 at resolution {resolution}: {jaccard(c1, c2):.3f}")
