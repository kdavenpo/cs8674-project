"""Score the decompositions (step 1c, DECISIONS 30).

Each decomposition (C0, C1, C2, and C3 once analysis.reconcile has built it) is scored on
both graphs, static and dynamic:
    SM   structural modularity (Jin et al.): cohesion minus coupling; higher is better
        (SM's two terms, cohesion and coupling, are also saved: SM_cohesion, SM_coupling)
    ICP  share of the graph's weight that crosses services; lower is better

Also: Jaccard between C1 and C2 and between C3 and each parent, and the controllers each
decomposition splits. Results are saved to metric_result. The resolution sweep is
scratch/resolution_sweep.py.

Every score is taken over the nodes the run reached (DECISIONS 56): the dynamic graph has no
edge to a node no request reached, so C2 leaves each one on its own, and counting those would
judge C2 on nodes it had nothing to go on. The others are listed, with where C1 put them.

Usage: python -m analysis.metrics data/project.db 2026-10-25-run1
"""
import sys
from collections import Counter, defaultdict
from itertools import combinations

from analysis.graphs import controllers, dynamic_graph, labels, reached, static_graph
from loader.db import connect

DECOMPOSITIONS = ("C0", "C1", "C2", "C3")
DELTA = 0.35                      # Jaccard below this: the two decompositions differ (Ren et al.)
METRICS = ("SM", "SM_cohesion", "SM_coupling", "ICP", "controllers_split", "jaccard_C1", "jaccard_C2")


def present(con):
    """The decompositions saved so far, in order: C0, C1, C2, and C3 once it exists."""
    found = {d for d, in con.execute("SELECT decomp_id FROM decomposition")}
    return [d for d in DECOMPOSITIONS if d in found]


def saved(con, decomp_id):
    """{node: cluster id} for a saved decomposition."""
    return dict(con.execute(
        "SELECT node_id, cluster_id FROM assignment WHERE decomp_id = ?", (decomp_id,)))


def sm_parts(membership, edges):
    """SM's two terms (Jin et al.): (cohesion, coupling); SM = cohesion - coupling.

    Cohesion is the mean of mu_i / m_i^2 over the services; coupling the mean of
    sigma_ij / (2 m_i m_j) over all k(k-1)/2 pairs of services. mu_i is the weight
    inside service i, sigma_ij the weight between i and j, m_i the number of nodes in i.
    Weights are divided by the largest weight.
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
    # Cohesion: how densely each service is linked inside, averaged over the services.
    # A one-node service has no inside links, so it counts as 0 and pulls the average down.
    cohesion = sum(inside[i] / size[i] ** 2 for i in size) / k
    if k == 1:
        return cohesion, 0.0
    # Coupling: how densely each pair of services is linked, averaged over all k(k-1)/2 pairs.
    coupling = sum(w / (2 * size[i] * size[j]) for (i, j), w in between.items())
    return cohesion, coupling / (k * (k - 1) / 2)


def sm(membership, edges):
    """Structural modularity: cohesion minus coupling (see sm_parts)."""
    cohesion, coupling = sm_parts(membership, edges)
    return cohesion - coupling


def icp(membership, edges):
    """Share of the total edge weight that crosses services."""
    crossing = sum(w for (a, b), w in edges.items() if membership[a] != membership[b])
    return crossing / sum(edges.values())


def jaccard(a, b):
    """Pair-counting Jaccard: pairs together in both / pairs together in either.

    1 when the two put exactly the same nodes together, 0 when they share no pair.
    """
    def together(m):
        return {p for p in combinations(sorted(m), 2) if m[p[0]] == m[p[1]]}
    either = together(a) | together(b)
    return len(together(a) & together(b)) / len(either) if either else 1.0


def within(keep, membership, edges=None):
    """The part of a decomposition on the nodes in keep (DECISIONS 56), and of a graph if given."""
    part = {n: c for n, c in membership.items() if n in keep}
    if edges is None:
        return part
    return part, {(a, b): w for (a, b), w in edges.items() if a in keep and b in keep}


def split_controllers(con, membership):
    """The controllers whose endpoints are in more than one service (of the endpoints membership holds)."""
    return sorted(c for c, endpoints in controllers(con).items()
                  if len({membership[e] for e in endpoints if e in membership}) > 1)


def save_results(con, metrics, rows):
    """Replace the saved results for these metrics (each step keeps its own) with rows of
    (decomp_id, metric, scope, value)."""
    con.execute(f"DELETE FROM metric_result WHERE metric IN ({', '.join('?' * len(metrics))})", metrics)
    con.executemany("INSERT INTO metric_result (decomp_id, metric, scope, cluster_id, value) "
                    "VALUES (?, ?, ?, NULL, ?)", rows)
    con.commit()


def score_all(con, run_id):
    """Score C0, C1 and C2 (and C3 if built), save the results, and return them with the memberships."""
    keep = reached(con, run_id)
    graphs = {"static": static_graph(con)[1], "dynamic": dynamic_graph(con, run_id)[1]}
    graphs = {scope: within(keep, {}, edges)[1] for scope, edges in graphs.items()}
    decomps = {d: within(keep, saved(con, d)) for d in present(con)}
    rows = []                     # (decomp_id, metric, scope, value)
    for d, membership in decomps.items():
        for scope, edges in graphs.items():
            cohesion, coupling = sm_parts(membership, edges)
            rows += [(d, "SM", scope, cohesion - coupling), (d, "SM_cohesion", scope, cohesion),
                     (d, "SM_coupling", scope, coupling), (d, "ICP", scope, icp(membership, edges))]
        rows.append((d, "controllers_split", "decomposition", len(split_controllers(con, membership))))
    # Jaccard: C1 against C2 (RQ1), and how far C3 moved from each parent (RQ3).
    pairs = [("C2", "C1")] + ([("C3", "C1"), ("C3", "C2")] if "C3" in decomps else [])
    rows += [(d, f"jaccard_{p}", "decomposition", jaccard(decomps[p], decomps[d])) for d, p in pairs]

    save_results(con, METRICS, rows)
    return rows, decomps


def main(db_path, run_id):
    con = connect(db_path)
    rows, decomps = score_all(con, run_id)
    value = {(d, m, s): v for d, m, s, v in rows}

    every = saved(con, "C1")
    left_out = sorted(set(every) - set(decomps["C1"]))
    print(f"\nScored over the {len(decomps['C1'])} of {len(every)} nodes the run reached (DECISIONS 56)."
          + (f" Not reached ({len(left_out)}), with C1's service for each:" if left_out else ""))
    names = labels(con)
    for n in sorted(left_out, key=lambda n: (every[n], names[n])):
        print(f"    C1 service {every[n]:>2}  {names[n]}")
    print("Services with a node the run reached: "
          + ", ".join(f"{d} {len(set(m.values()))}" for d, m in decomps.items()))

    print("\n           cohesion static  coupling static  cohesion dynamic  coupling dynamic")
    for d in decomps:
        print(f"  {d}       {value[d, 'SM_cohesion', 'static']:>15.3f}"
              f"  {value[d, 'SM_coupling', 'static']:>15.3f}"
              f"  {value[d, 'SM_cohesion', 'dynamic']:>16.3f}"
              f"  {value[d, 'SM_coupling', 'dynamic']:>16.3f}")

    j = value["C2", "jaccard_C1", "decomposition"]
    print(f"\nJaccard C1-C2: {j:.3f} ({'different' if j < DELTA else 'similar'}; cut-off {DELTA})")
    if "C3" in decomps:
        print(f"Jaccard C3-C1: {value['C3', 'jaccard_C1', 'decomposition']:.3f}; "
              f"C3-C2: {value['C3', 'jaccard_C2', 'decomposition']:.3f}")


if __name__ == "__main__":
    main(*sys.argv[1:3])
