"""
Build the static and dynamic class graphs from the project database.

Both graphs share one node set: every analyzed class (node_type 'class' or 'entity'). 
Edges are undirected class pairs with a weight; weights are computed here, never stored 
(schema note on edge_fact).

    static_graph(con)          Filippone et al.'s edge-type weights (memo §3)
    dynamic_graph(con, run_id) traffic-weighted co-reach (design §7)
"""

from collections import defaultdict
from itertools import combinations

# Filippone et al.: the weight of a class pair is the sum of the weights of the edge 
# types present between them; how many of each is ignored.
FILIPPONE = {
    "persists": 1.0,
    "calls": 0.8,
    "uses": 0.6,
    "references": 0.2,
    "extends": 0.0,
}

def class_nodes(con):
    """Every analyzed class, sorted, so the graphs list nodes in one order."""
    rows = con.execute(
        "SELECT node_id FROM node WHERE node_type IN ('class', 'entity') ORDER BY node_id"
    )
    return [r[0] for r in rows]

def pair(a, b):
    """An undirected pair as a sorted tuple."""
    return (a, b) if a < b else (b, a)

def static_graph(con, weights=FILIPPONE):
    """
    Return (nodes, {pair: weight}) for the static signal.

    Method ends are rolled up to their class. Edges to tables are not class pairs; 
    instead two classes that map the same table get a persists edge (DECISIONS 10). 
    Pairs whose weight is 0 (extends only) are left out.
    """
    nodes = class_nodes(con)
    known = set(nodes)
    owner = dict(con.execute(
        "SELECT node_id, parent_class FROM node WHERE node_type = 'method'"
    ))

    def to_class(node_id):
        return owner.get(node_id, node_id)

    types = defaultdict(set)
    tables = defaultdict(set)
    rows = con.execute(
        "SELECT src_node, dst_node, edge_type, measure FROM edge_fact WHERE signal = 'static'"
    )
    for src, dst, edge_type, measure in rows:
        if measure == "maps_table":
            tables[dst].add(src)
            continue
        a, b = to_class(src), to_class(dst)
        if a == b or a not in known or b not in known:
            continue
        types[pair(a, b)].add(edge_type)

    for classes in tables.values():
        for a, b in combinations(sorted(classes), 2):
            types[pair(a, b)].add("persists")

    edges = {}
    for p, present in types.items():
        w = sum(weights[t] for t in present)
        if w > 0:
            edges[p] = w
    
    return nodes, edges 

def dynamic_graph(con, run_id):
    """
    Return (nodes, {pair: weight}) for the dynamic signal of one run.

    The weight of a pair is the traffic of the endpoints that reach both classes 
    divided by the traffic of the endpoints that reach either.
    """
    nodes = class_nodes(con)
    known = set(nodes)
    load = defaultdict(int)
    for endpoint, n in con.execute(
        "SELECT endpoint, num_requests FROM endpoint_load WHERE run_id = ?", (run_id,)
    ):
        load[endpoint] += n
    if not load:
        raise ValueError(f"no endpoint_load rows for run {run_id!r}")

    reached_by = defaultdict(set)
    for endpoint, node_id in con.execute(
        "SELECT endpoint, node_id FROM endpoint_reach WHERE unit_level = 'class'"
    ):
        if node_id in known and load[endpoint] > 0:
            reached_by[node_id].add(endpoint)

    edges = {}
    for a, b in combinations(sorted(reached_by), 2):
        both = reached_by[a] & reached_by[b]
        if not both:
            continue
        either = reached_by[a] | reached_by[b]
        edges[(a, b)] = sum(load[e] for e in both) / sum(load[e] for e in either)
    return nodes, edges
