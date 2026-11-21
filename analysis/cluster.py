"""Cluster the graphs with Leiden and save the decompositions (step 1b).

    C0  starting system   each node's service (node.parent_service)
    C1  Leiden, static    memo §3
    C2  Leiden, dynamic   memo §3

Clustering again deletes C3, which is built from C1 and C2 (analysis.reconcile).

The nodes are endpoints and classes, with each controller replaced by its endpoints
(DECISIONS 29). In C1 and C2, superclasses are then placed with most of their subclasses
(DECISIONS 2). HDBSCAN was tried and dropped (DECISIONS 28).

Usage: python -m analysis.cluster data/project.db 2026-10-25-run1
"""
import json
import random
import sys
from collections import Counter, defaultdict

import igraph

from analysis.graphs import dynamic_graph, labels, reached, static_graph
from analysis.metrics import jaccard, within
from loader.db import connect

SEED = 42
CHECK_SEEDS = range(1, 11)        # memo §3: C1 and C2 re-run under other seeds (DECISIONS 55)
RESOLUTION = 1.0                  # higher: more, smaller services; lower: fewer, larger
LEIDEN = {"objective_function": "modularity", "n_iterations": -1}   # -1: repeat until stable


def leiden(nodes, edges, seed=SEED, resolution=RESOLUTION):
    """{node: community number}, Leiden with the memo §3 settings."""
    index = {n: i for i, n in enumerate(nodes)}
    graph = igraph.Graph(n=len(nodes), edges=[(index[a], index[b]) for a, b in edges])
    random.seed(seed)             # python-igraph draws from Python's random module
    parts = graph.community_leiden(weights=list(edges.values()), resolution=resolution, **LEIDEN)
    return {n: parts.membership[i] for n, i in index.items()}


def groups(membership):
    """Clusters as sorted lists of nodes, largest first."""
    found = defaultdict(list)
    for n, label in membership.items():
        found[label].append(n)
    return sorted((sorted(m) for m in found.values()), key=lambda m: (-len(m), m[0]))


def membership(clusters):
    """{node: cluster number} from a list of clusters."""
    return {n: i for i, members in enumerate(clusters) for n in members}


def place_superclasses(clusters, extends):
    """DECISIONS 2: move each superclass to the cluster holding most of its direct subclasses.

    extends is a list of (subclass, superclass) pairs. Superclasses of superclasses go last,
    so they follow where their subclasses were placed. A tie goes to the first cluster in
    the list (the larger). Returns the new clusters and the classes moved.
    """
    where = membership(clusters)
    below = defaultdict(set)      # superclass -> its direct subclasses
    for sub, sup in extends:
        if sub in where and sup in where:
            below[sup].add(sub)

    def depth(c):                 # 0 for a class with no subclasses here, 1 above that, ...
        return 1 + max(depth(s) for s in below[c]) if c in below else 0

    moved = []
    for sup in sorted(below, key=lambda c: (depth(c), c)):
        votes = Counter(where[s] for s in below[sup])
        target = min(votes, key=lambda i: (-votes[i], i))       # most subclasses; a tie to the larger
        if where[sup] != target:
            where[sup] = target
            moved.append(sup)
    return groups(where), moved


def cluster(nodes, edges, extends, seed=SEED, resolution=RESOLUTION):
    """Leiden, then superclass placement: (clusters, superclasses moved)."""
    return place_superclasses(groups(leiden(nodes, edges, seed, resolution)), extends)


def extends_pairs(con):
    """The (subclass, superclass) pairs."""
    return con.execute("SELECT src_node, dst_node FROM edge_fact WHERE edge_type = 'extends'").fetchall()


def drop(con, decomp_id):
    """Delete one decomposition and everything saved for it."""
    # Children before parents, so the foreign keys allow each delete.
    con.execute("DELETE FROM decomp_parent WHERE decomp_id = ? OR parent_decomp_id = ?",
                (decomp_id, decomp_id))
    for table in ("metric_result", "assignment", "cluster", "decomposition"):
        con.execute(f"DELETE FROM {table} WHERE decomp_id = ?", (decomp_id,))


def save(con, decomp_id, name, algorithm, params, clusters, labels=None):
    """Replace one decomposition with these clusters (cluster ids '0', '1', ... largest first)."""
    drop(con, decomp_id)
    con.execute("INSERT INTO decomposition (decomp_id, name, algorithm, params_json, status) "
                "VALUES (?, ?, ?, ?, 'saved')", (decomp_id, name, algorithm, json.dumps(params)))
    for i, members in enumerate(clusters):
        con.execute("INSERT INTO cluster (decomp_id, cluster_id, label) VALUES (?, ?, ?)",
                    (decomp_id, str(i), labels[i] if labels else None))
        con.executemany("INSERT INTO assignment (decomp_id, node_id, cluster_id) VALUES (?, ?, ?)",
                        [(decomp_id, n, str(i)) for n in members])


def cluster_all(con, run_id):
    """Build both graphs, run Leiden on each, save C0, C1 and C2; return their clusters.

    C3 is built from C1 and C2, so it is deleted here; analysis.reconcile builds it again
    from its moves file.
    """
    drop(con, "C3")
    con.execute("DELETE FROM annotation WHERE kind = 'c3_move'")
    static = static_graph(con)
    dynamic = dynamic_graph(con, run_id)
    extends = extends_pairs(con)
    keep = set(reached(con, run_id))      # the seed check, like the scores, is over these (DECISIONS 56)
    out = {}

    parent_service = dict(con.execute("SELECT node_id, parent_service FROM node"))
    service = {n: parent_service[n] for n in static[0]}
    out["C0"] = groups(service)
    save(con, "C0", "Starting system", "parent_service", {}, out["C0"],
         labels=[service[m[0]] for m in out["C0"]])

    for decomp_id, name, (nodes, edges), graph in (
            ("C1", "Leiden, static", static, {"graph": "static", "weights": "Filippone"}),
            ("C2", "Leiden, dynamic", dynamic, {"graph": "dynamic", "run_id": run_id})):
        out[decomp_id], moved = cluster(nodes, edges, extends)
        # Seed check (DECISIONS 55): how many other seeds give exactly the same services, and how
        # close the others come (Jaccard with seed 42's), since nodes with few edges can land anywhere.
        # Both over the nodes the run reached, as the scores are (DECISIONS 56).
        def services(clusters):
            return {frozenset(n for n in c if n in keep) for c in clusters} - {frozenset()}
        others = [cluster(nodes, edges, extends, seed=s)[0] for s in CHECK_SEEDS]
        same = services(out[decomp_id])
        close = [jaccard(within(keep, membership(out[decomp_id])), within(keep, membership(o))) for o in others]
        params = {**graph, **LEIDEN, "resolution": RESOLUTION, "seed": SEED,
                  "seeds_matching": f"{sum(services(o) == same for o in others)}/{len(CHECK_SEEDS)}",
                  "seeds_jaccard_mean": round(sum(close) / len(close), 3), "seeds_jaccard_min": round(min(close), 3),
                  "superclasses_moved": moved}
        save(con, decomp_id, name, "leiden", params, out[decomp_id])

    con.commit()
    return out


def main(db_path, run_id):
    con = connect(db_path)
    clusters = cluster_all(con, run_id)
    name_of = labels(con)
    for decomp_id in clusters:
        name, params = con.execute("SELECT name, params_json FROM decomposition WHERE decomp_id = ?",
                                   (decomp_id,)).fetchone()
        params = json.loads(params)
        notes = []
        if "seeds_matching" in params:
            notes.append(f"same as seed {SEED} under {params['seeds_matching']} other seeds, Jaccard with it "
                         f"mean {params['seeds_jaccard_mean']:.3f}, lowest {params['seeds_jaccard_min']:.3f}")
        if params.get("superclasses_moved"):
            notes.append("moved: " + ", ".join(name_of[n] for n in params["superclasses_moved"]))
        print(f"\n{decomp_id}  {name}: {len(clusters[decomp_id])} clusters. " + "; ".join(notes))
        for i, members in enumerate(clusters[decomp_id]):
            print(f"  {i:>2}  " + ", ".join(name_of[n] for n in members))


if __name__ == "__main__":
    main(*sys.argv[1:3])
