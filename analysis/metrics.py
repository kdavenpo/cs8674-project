"""Score the decompositions (step 1c, DECISIONS 30).

Each decomposition (C0, C1, C2) is scored on both graphs, static and dynamic:
    SM   structural modularity (Jin et al.): cohesion minus coupling; higher is better
    ICP  share of the graph's weight that crosses services; lower is better
Also: Jaccard between C1 and C2, the controllers each decomposition splits, and a
resolution sweep. Results are saved to metric_result.

Usage: python -m analysis.metrics data/project.db 2026-10-25-run1
"""
import sys
from collections import Counter, defaultdict
from itertools import combinations

from analysis.cluster import groups, leiden, place_superclasses
from analysis.graphs import controllers, dynamic_graph, static_graph
from loader.db import connect

DECOMPOSITIONS = ("C0", "C1", "C2")
RESOLUTIONS = (0.5, 0.75, 1.0, 1.5, 2.0)
DELTA = 0.35                      # Jaccard below this: the two decompositions differ


def saved(con, decomp_id):
    """{node: cluster id} for a saved decomposition."""
    return dict(con.execute(
        "SELECT node_id, cluster_id FROM assignment WHERE decomp_id = ?", (decomp_id,)))


def sm(membership, edges):
    """Structural modularity: mean of mu_i / m_i^2 minus mean of sigma_ij / (2 m_i m_j).

    mu_i is the weight inside service i, sigma_ij the weight between services i and j,
    m_i the number of nodes in service i. Weights are divided by the largest weight.
    """
    top = max(edges.values())
    size = Counter(membership.values())
    inside = defaultdict(float)
    between = defaultdict(float)
    for (a, b), w in edges.items():
        i, j = membership[a], membership[b]
        if i == j:
            inside[i] += w / top
        else:
            between[min(i, j), max(i, j)] += w / top
    k = len(size)
    cohesion = sum(inside[i] / size[i] ** 2 for i in size) / k
    if k == 1:
        return cohesion
    coupling = sum(w / (2 * size[i] * size[j]) for (i, j), w in between.items())
    return cohesion - coupling / (k * (k - 1) / 2)


def icp(membership, edges):
    """Share of the total edge weight that crosses services."""
    crossing = sum(w for (a, b), w in edges.items() if membership[a] != membership[b])
    return crossing / sum(edges.values())


def jaccard(a, b):
    """Pair-counting Jaccard: pairs together in both / pairs together in either."""
    nodes = sorted(a)
    together_a = {p for p in combinations(nodes, 2) if a[p[0]] == a[p[1]]}
    together_b = {p for p in combinations(nodes, 2) if b[p[0]] == b[p[1]]}
    either = together_a | together_b
    return len(together_a & together_b) / len(either) if either else 1.0


def split_controllers(con, membership):
    """The controllers whose endpoints are in more than one service."""
    return sorted(c for c, endpoints in controllers(con).items()
                  if len({membership[e] for e in endpoints}) > 1)


def leiden_at(nodes, edges, extends, resolution):
    """{node: cluster} from Leiden at one resolution, superclasses placed as in step 1b."""
    clusters, _ = place_superclasses(groups(leiden(nodes, edges, resolution=resolution)), extends)
    return {n: i for i, members in enumerate(clusters) for n in members}


def sweep(con, run_id):
    """[(resolution, clusters in C1, clusters in C2, Jaccard C1-C2)] across RESOLUTIONS."""
    static, dynamic = static_graph(con), dynamic_graph(con, run_id)
    extends = con.execute(
        "SELECT src_node, dst_node FROM edge_fact WHERE edge_type = 'extends'").fetchall()
    rows = []
    for r in RESOLUTIONS:
        c1 = leiden_at(*static, extends, r)
        c2 = leiden_at(*dynamic, extends, r)
        rows.append((r, len(set(c1.values())), len(set(c2.values())), jaccard(c1, c2)))
    return rows


def score_all(con, run_id):
    """Score C0, C1 and C2, save the results, and return them with the sweep."""
    graphs = {"static": static_graph(con)[1], "dynamic": dynamic_graph(con, run_id)[1]}
    decomps = {d: saved(con, d) for d in DECOMPOSITIONS}
    rows = []
    for d, membership in decomps.items():
        for scope, edges in graphs.items():
            rows.append((d, "SM", scope, sm(membership, edges)))
            rows.append((d, "ICP", scope, icp(membership, edges)))
        rows.append((d, "controllers_split", "decomposition",
                     len(split_controllers(con, membership))))
    rows.append(("C2", "jaccard_C1", "decomposition", jaccard(decomps["C1"], decomps["C2"])))

    con.execute("DELETE FROM metric_result WHERE metric IN ('SM', 'ICP', 'controllers_split', 'jaccard_C1')")
    con.executemany(
        "INSERT INTO metric_result (decomp_id, metric, scope, cluster_id, value) "
        "VALUES (?, ?, ?, NULL, ?)", rows)
    con.commit()
    return rows, decomps, sweep(con, run_id)


def main(db_path, run_id):
    con = connect(db_path)
    rows, decomps, swept = score_all(con, run_id)
    value = {(d, m, s): v for d, m, s, v in rows}
    names = dict(con.execute("SELECT node_id, name FROM node"))

    print("\n           SM static  SM dynamic  ICP static  ICP dynamic  clusters  controllers split")
    for d in DECOMPOSITIONS:
        split = split_controllers(con, decomps[d])
        print(f"  {d}       {value[d, 'SM', 'static']:>8.3f}  {value[d, 'SM', 'dynamic']:>10.3f}"
              f"  {value[d, 'ICP', 'static']:>10.3f}  {value[d, 'ICP', 'dynamic']:>11.3f}"
              f"  {len(set(decomps[d].values())):>8}  "
              + (", ".join(names[c] for c in split) or "none"))

    j = value["C2", "jaccard_C1", "decomposition"]
    print(f"\nJaccard C1-C2: {j:.3f} ({'different' if j < DELTA else 'similar'}; cut-off {DELTA})")
    print("\nResolution sweep:  resolution  C1 clusters  C2 clusters  Jaccard C1-C2")
    for r, k1, k2, jr in swept:
        print(f"                   {r:>10}  {k1:>11}  {k2:>11}  {jr:>13.3f}")


if __name__ == "__main__":
    main(*sys.argv[1:3])

