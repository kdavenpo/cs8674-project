"""What the app shows, as plain functions (no Streamlit), so they can be tested.

    Study(db_path, run_id)   the graphs, traffic and calls, loaded once
    study.score(membership)  SM, cohesion, coupling and ICP against both graphs, remote calls
                             per request and, with a measured call cost, the estimated p95;
                             controllers split and services spanning more than one team
    study.jaccard(a, b)      Jaccard between two decompositions
    (scores and Jaccard over the nodes the run reached, DECISIONS 56)
    positions(...)           one fixed position per node, computed once and saved (x, y)
    teams(con)               each node's team: the starting service that owns it (DECISIONS 41)
    spanning(m, teams)       the services whose nodes come from more than one team
    goals_served(change)     the goals a change of metrics helps, and those it hurts
    moves_file(db_path)      the C3 moves file for a database: one per system
    latest_run(db_path)      the latest load-test run loaded into a database
"""
import json
import random
from pathlib import Path

import igraph 

from analysis.cluster import cluster, extends_pairs, membership
from analysis.graphs import dynamic_graph, labels, reached, static_graph
from analysis.metrics import icp, jaccard, saved, sm_parts, split_controllers, within
from analysis.runtime import calls_by_endpoint, estimated_p95, remote_calls, run_stats, weighted
from loader.db import connect

# The metrics the app's tables show, in order: {score() name: (label, which way is better)};
# "" means context only. SM's two terms stay in score() and the database; the tables show SM and ICP.
# Splitting a controller is neither better nor worse: endpoints are nodes so that it can happen.
BETTER = {
    "services": ("Services", ""),
    "controllers split": ("Controllers split", ""),
    "services spanning teams": ("Services spanning more than 1 team", "lower"),
    "SM, code": ("Structural modularity (SM), against code", "higher"),
    "SM, traffic": ("Structural modularity (SM), against traffic", "higher"),
    "ICP, code": ("Inter-call percentage (ICP), against code", "lower"),
    "ICP, traffic": ("Inter-call percentage (ICP), against traffic", "lower"),
    "remote calls per request": ("Remote calls per request", "lower"),
    "estimated p95 (ms)": ("Estimated p95 latency (ms)", "lower"),
}

# The goals in the app's "Which metrics fit your goal": {goal: {score() name: which way is better}}.
# Owning data has no metric, so it is not here.
GOALS = {
    "independent teams": {"services spanning teams": "lower", "SM, code": "higher", "ICP, code": "lower"},
    "independent releases": {"SM, code": "higher", "ICP, code": "lower"},
    "fast responses": {"remote calls per request": "lower", "estimated p95 (ms)": "lower"},
    "scaling busy parts": {"SM, traffic": "higher", "ICP, traffic": "lower"},
    "containing failures": {"remote calls per request": "lower"},
    "fewer moving parts": {"services": "lower"},
}


def goals_served(change):
    """(helps, hurts) for a change of metrics {score() name: change}: the goals whose metrics all
    move the better way, and those whose metrics all move the worse way. A goal whose metrics
    move both ways, or not at all, is in neither."""
    helps, hurts = [], []
    for goal, metrics in GOALS.items():
        ways = {(change[k] > 0) == (better == "higher") for k, better in metrics.items() if change.get(k)}
        if ways == {True}:
            helps.append(goal)
        elif ways == {False}:
            hurts.append(goal)
    return helps, hurts


# The pilot's database kept its first name; every other system's moves file is named after its database.
SYSTEM_OF = {"project": "petclinic"}


def moves_file(db_path):
    """moves/<system>_c3.csv: data/project.db -> moves/petclinic_c3.csv, data/cargo.db -> moves/cargo_c3.csv."""
    stem = Path(db_path).stem
    return Path("moves") / f"{SYSTEM_OF.get(stem, stem)}_c3.csv"


def latest_run(db_path):
    """The latest load-test run in a database's endpoint_load, or None."""
    con = connect(db_path)
    try:
        return con.execute("SELECT MAX(run_id) FROM endpoint_load").fetchone()[0]
    finally:
        con.close()


class Study: 
    """Everything the app needs from one database and one load-test run."""

    def __init__(self, db_path, run_id, cost_file=None):
        self.con = connect(db_path)
        self.nodes, self.static = static_graph(self.con)
        self.dynamic = dynamic_graph(self.con, run_id)[1]
        self.reached = set(reached(self.con, run_id))
        self.scored = {"code": within(self.reached, {}, self.static)[1], "traffic": self.dynamic}
        self.extends = extends_pairs(self.con)
        self.calls = calls_by_endpoint(self.con)
        stats = run_stats(self.con, run_id)
        self.load = {e: s[0] for e, s in stats.items()}
        self.p95 = {e: s[2] for e, s in stats.items()}
        # the starting system's own remote calls are already in the measured p95 (DECISIONS 61)
        self.baseline = {e: remote_calls(saved(self.con, "C0"), self.calls.get(e, [])) for e in self.load}
        self.call_ms = json.loads(Path(cost_file).read_text(encoding="utf-8"))["call_ms"] if cost_file else None
        self.name_of = labels(self.con)
        self.positions = positions(self.con, self.nodes, self.static)
        self.teams = teams(self.con)

    def saved(self, decomp_id):
        return saved(self.con, decomp_id)

    def leiden(self, graph, resolution):
        """C1 (graph "static") or C2 ("dynamic") at another resolution; not saved."""
        edges = self.static if graph == "static" else self.dynamic 
        return membership(cluster(self.nodes, edges, self.extends, resolution=resolution)[0])

    def jaccard(self, a, b):
        return jaccard(within(self.reached, a), within(self.reached, b))

    def score(self, m):
        """The pilot's metrics for one decomposition: {name: value}, over the nodes the run reached."""
        part = within(self.reached, m)
        out = {"services": len(set(part.values()))}
        for scope, edges in self.scored.items():
            cohesion, coupling = sm_parts(part, edges)
            out |= {f"SM, {scope}": cohesion - coupling, f"cohesion, {scope}": cohesion,
                    f"coupling, {scope}": coupling, f"ICP, {scope}": icp(part, edges)}
        remote = {e: remote_calls(m, self.calls.get(e, [])) for e in self.load}
        out["remote calls per request"] = weighted(self.load, remote)
        if self.call_ms is not None: 
            out["estimated p95 (ms)"] = estimated_p95(self.load, self.p95, remote, self.call_ms, self.baseline)
        out["controllers split"] = len(split_controllers(self.con, part))
        out["services spanning teams"] = len(spanning(part, self.teams))
        return out   


def positions(con, nodes, edges, seed=42):
    """{node: (x, y)}, the same in every view: computed once from the static graph
    (Fruchterman-Reingold with a fixed seed) and saved in node.x and node.y; later calls read them."""
    found = {n: (x, y) for n, x, y in con.execute("SELECT node_id, x, y FROM node WHERE x IS NOT NULL")}
    if set(nodes) <= found.keys():
        return {n: found[n] for n in nodes}
    index = {n: i for i, n in enumerate(nodes)}
    graph = igraph.Graph(n=len(nodes), edges=[(index[a], index[b]) for a, b in edges])
    random.seed(seed)           # python-igraph draws from Python's random module 
    coords = graph.layout_fruchterman_reingold(weights=list(edges.values())).coords
    con.executemany("UPDATE node SET x = ?, y = ? WHERE node_id = ?", [(x, y, n) for n, (x, y) in zip(nodes, coords)])
    con.commit()
    return {n: (x, y) for n, (x, y) in zip(nodes, coords)}

def teams(con):
    """{node: team}: the starting service that owns it (an endpoint: its controller's service)."""
    return {n: s.removeprefix("service:") for n, s in con.execute(
        "SELECT node_id, parent_service FROM node WHERE node_type IN ('endpoint', 'class', 'entity')")}

def spanning(m, team):
    """{service: [teams]} for the services whose nodes come from more than one team."""
    found = {}
    for n, s in m.items():
        found.setdefault(s, set()).add(team[n])
    return {s: sorted(t) for s, t in found.items() if len(t) > 1}
                     