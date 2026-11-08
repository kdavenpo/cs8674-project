"""Build C3, the expert's reconciliation of C1 and C2, from a moves file (freeze memo §1).

C3 starts as a copy of the starting parent: the one of C1 and C2 with the higher SM, averaged
over its two scores, measured against the code and against the traffic; a tie goes to C1
(DECISIONS 39). Each move then puts one node, an endpoint or a class, into another service
(DECISIONS 17); nothing is re-clustered. After the moves, a service with no endpoint merges into
the service that persists its classes most, and a service of one class is flagged as an outlier
(memo §1 rule 5). C3 is saved as a child of both parents, and every move is recorded.

The moves file is a CSV with one row per move, applied in order:

    node,to,reason,guidance
    GET /owners,Owner,keeps the owner list with the other owner endpoints,followed

  node      the node to move: an endpoint ("GET /owners"), a class ("PetValidator"), or a class
            whose name two services share, with its service ("Vet (vets)")
  to        a node already in the destination service, or "new" for a service of its own
  reason    why (memo §1 rule 4)
  guidance  "followed" or "departed": whether the move follows the memo's guidance

Run after analysis.metrics, which scores the parents; run metrics and runtime again afterwards
to score C3.

Usage: python -m analysis.reconcile data/project.db moves/petclinic_c3.csv
"""
import csv
import json
import sys
from collections import Counter, defaultdict

from analysis.cluster import groups, save
from analysis.metrics import saved
from loader.db import connect 

PARENTS = ("C1", "C2")
GUIDANCE = ("followed", "departed")

def starting_parent(sm):
    """The parent C3 starts from, and each parent's average SM. sm {(decomp_id, scope): SM}."""
    average = {d: (sm[d, "static"] + sm[d, "dynamic"]) / 2 for d in PARENTS}
    return ("C2" if average["C2"] > average["C1"] else "C1"), average


def labels(con):
    """{label: node_id} for the graph's nodes: endpoint names and class names, with the 
    service added when two classes share a name, as analysis.cluster prints them."""
    rows = con.execute("SELECT node_id, node_type, name, parent_service FROM node "
                       "WHERE node_type IN ('endpoint', 'class', 'entity')").fetchall()
    shared = {n for n, k in Counter(name for _, t, name, _ in rows if t != "endpoint").items() if k > 1}
    found = {}
    for node_id, node_type, name, service in rows: 
        if node_type != "endpoint" and name in shared:
            name = f"{name} ({service.removeprefix('service:')})"
        found[name] = node_id
    return found


def read_moves(path):
    with open(path, encoding="utf-8", newline="") as f:
        moves = [{k: (v or "").strip() for k, v in row.items()} for row in csv.DictReader(f)]
    for i, m in enumerate(moves, start=2):      # line 1 is the header
        if m["guidance"] not in GUIDANCE:
            raise ValueError(f"line {i}: guidance must be 'followed' or 'departed', not {m['guidance']!r}")
        if not m["reason"]:
            raise ValueError(f"line {i}: every move needs a reason (memo §1 rule 4)")
    return moves


def apply_moves(membership, moves, node_of):
    """Apply the moves in order to a copy of membership ({node: service}); return it and a log
    of (node, from service, to service, move)"""
    membership = dict(membership)
    log = []
    for m in moves:
        for key in ("node", "to"):
            if m[key] != "new" and m[key] not in node_of: 
                raise ValueError(f"unknown node {m[key]!r}")
        node = node_of[m["node"]]
        if node not in membership:
            raise ValueError(f"{m['node']!r} is not a graph node (controllers are split into endpoints)")
        before = membership[node]
        if m["to"] == "new":
            after = f"new-{len(log) + 1}"
        else:
            after = membership[node_of[m["to"]]]
        if after == before:
            raise ValueError(f"{m['node']!r} is already in the service of {m['to']!r}")
        membership[node] = after
        log.append((node, before, after, m))        
    return membership, log


def clean_up(membership, endpoints, persists, node_type):
    """Memo §1 rule 5. A service with no endpoint merges into the service that persists its
    classes most; one that nothing persists stays, flagged. A service of one class is flagged.

    persists: [(source node, entity, value)] with each source already turned into a graph node.
    Returns (membership, merged [(service, into)], flagged [(service, why)]).
    """
    membership = dict(membership)
    merged, flagged = [], []
    for service, members in sorted(defaultdict_of(membership).items()):
        if any(n in endpoints for n in members):
            continue
        weight = Counter()
        for src, entity, value in persists:
            if entity in members and src in membership and membership[src] != service:
                weight[membership[src]] += value 
        if weight:
            into = max(sorted(weight), key=weight.get)
            for n in members:
                membership[n] = into
            merged.append((service, into))
        else:
            flagged.append((service, "no endpoint, and no other service persists its classes"))
    for service, members in sorted(defaultdict_of(membership).items()):
        if len(members) == 1 and node_type[members[0]] in ("class", "entity"):
            flagged.append((service, "a service of one class (outlier)"))
    return membership, merged, flagged 


def defaultdict_of(membership):
    found = defaultdict(list)
    for n, s in membership.items():
        found[s].append(n)
    return found


def agrees_with(node, c3, parents):
    """Which parent the node's C3 placement agrees with: the parent sharing more of its
    service-mates, 'both' on a tie with any shared, 'neither' if none are shared."""
    mates = {n for n, s in c3.items() if s==c3[node]} - {node}
    shared = {d: len(mates & ({n for n, s in m.items() if s == m[node]} - {node}))
              for d, m in parents.items()}
    if not any(shared.values()):
        return "neither"
    best = max(shared.values())
    winners = [d for d in PARENTS if shared[d] == best]
    return winners[0] if len(winners) == 1 else "both"


def graph_persists(con, known): 
    """Persist rows as (graph node, entity, value): a method's row counts for its class."""
    parent = dict(con.execute("SELECT node_id, parent_class FROM node"))
    return [(parent.get(src, src), dst, value) for src, dst, value in con.execute(
        "SELECT src_node, dst_node, value FROM edge_fact "
        "WHERE edge_type = 'persists' AND measure IN ('persist_read', 'persist_write')")
            if parent.get(src, src) in known  ]


def reconcile(con, moves_path):
    """Build and save C3; return a report of what was done."""
    sm = {(d, s): v for d, s, v in con.execute(
        "SELECT decomp_id, scope, value FROM metric_result WHERE metric = 'SM' AND decomp_id IN ('C1', 'C2')")}
    if len(sm) != 4:
        raise ValueError("score C1 and C2 first: python -m analysis.metrics <db> <run_id>")
    start, average = starting_parent(sm)
    parents = {d: saved(con, d) for d in PARENTS}
    node_type = dict(con.execute("SELECT node_id, node_type FROM node"))
    endpoints = {n for n in parents[start] if node_type[n] == "endpoint"}

    moves = read_moves(moves_path)
    c3, log = apply_moves(parents[start], moves, labels(con))
    c3, merged, flagged = clean_up(c3, endpoints, graph_persists(con, set(c3)), node_type)

    clusters = groups(c3)
    params = {"starting_parent": start, "average_SM": average, "moves_file": str(moves_path),
              "moves": len(log), "merged": merged, "flagged": flagged}
    # Rebuild C3 from scratch: its parents, clusters, assignment and move records.
    con.execute("DELETE FROM annotation WHERE kind IN ('c3_move')")
    save(con, "C3", "Reconciled", "reconcile", params, clusters)
    con.executemany("INSERT INTO decomp_parent (decomp_id, parent_decomp_id) VALUES ('C3', ?)",
                    [(d,) for d in PARENTS])
    new_id = {n: cid for n, cid in con.execute("SELECT node_id, cluster_id FROM assignment WHERE decomp_id = 'C3'")}
    report = []
    for node, before, after, m in log:
        agree = agrees_with(node, c3, parents)
        con.execute(
            "INSERT INTO annotation (target_type, target_id, kind, label, rationale, source, accepted) "
            "VALUES ('node', ?, 'c3_move', ?, ?, 'human', ?)",
            (node, json.dumps({"to": m["to"], "agrees_with": agree, "c3_service": new_id[node]}),
             m["reason"], 1 if m["guidance"] == "followed" else 0))
        report.append((m["node"], m["to"], m["guidance"], agree))
    con.commit()
    return start, average, report, merged, flagged, clusters 


def main(db_path, moves_path):
    con = connect(db_path)
    start, average, report, merged, flagged, clusters = reconcile(con, moves_path)
    print(f"\nStarting parent: {start} (average SM: C1 {average['C1']:.3f}, C2 {average['C2']:.3f})")
    print(f"Moves: {len(report)} ({sum(g == 'followed' for _, _, g, _ in report)} followed the guidance, "
          f"{sum(g == 'departed' for _, _, g, _ in report)} departed from it)")
    for node, to, guidance, agree in report:
        where = "a new service" if to == "new" else f"the service of {to}"
        print(f"  {node} -> {where}   ({guidance}; agrees with {agree})")
    for service, into in merged:
        print(f"Merged: service {service} (no endpoint) into {into}")
    for service, why in flagged:
        print(f"Flagged: service {service}: {why}")
    names = {n: k for k, n in labels(con).items()}
    print(f"\nC3  Reconciled: {len(clusters)} clusters")
    for i, members in enumerate(clusters):
        print(f"  {i:>2}  " + ", ".join(names[n] for n in members))
    print("\nNow run analysis.metrics and analysis.runtime again to score C3.")

if __name__ == "__main__":
    main(*sys.argv[1:3])


