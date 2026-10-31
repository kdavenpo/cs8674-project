"""One-off check (not committed): metrics for Leiden at resolution 0.5."""
from analysis.graphs import dynamic_graph, static_graph
from analysis.metrics import icp, leiden_at, sm, split_controllers
from analysis.runtime import calls_by_endpoint, remote_calls
from loader.db import connect

con = connect("data/project.db")
run = "2026-10-25-run1"
static, dynamic = static_graph(con), dynamic_graph(con, run)
extends = con.execute("SELECT src_node, dst_node FROM edge_fact WHERE edge_type = 'extends'").fetchall()
load = dict(con.execute("SELECT endpoint, SUM(num_requests) FROM endpoint_load "
                        "WHERE run_id = ? GROUP BY endpoint", (run,)))
calls = calls_by_endpoint(con)
names = dict(con.execute("SELECT node_id, name FROM node"))

for label, graph in (("C1 at 0.5 (static)", static), ("C2 at 0.5 (dynamic)", dynamic)):
    m = leiden_at(*graph, extends, 0.5)
    per_request = sum(load[e] * remote_calls(m, calls.get(e, [])) for e in load) / sum(load.values())
    split = [names[c] for c in split_controllers(con, m)] or ["none"]
    print(f"\n{label}: {len(set(m.values()))} services")
    print(f"  SM static {sm(m, static[1]):.3f}   SM dynamic {sm(m, dynamic[1]):.3f}   "
          f"ICP static {icp(m, static[1]):.3f}   ICP dynamic {icp(m, dynamic[1]):.3f}   "
          f"remote calls per request {per_request:.2f}   controllers split: {', '.join(split)}")
    for k in sorted(set(m.values())):
        print("   ", ", ".join(names[n] for n in sorted(m) if m[n] == k))