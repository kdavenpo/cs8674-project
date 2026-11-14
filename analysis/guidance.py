"""The memo's guidance for C3 (freeze memo §1), turned into a suggested move for each node that
C1 and C2 place differently (DECISIONS 42). The expert accepts a suggestion or departs from it;
either way the move is recorded with its reason.

For each endpoint, highest traffic first:
    1. keep writes local: prefer the parent whose service holds the endpoint's whole write path
       (the repositories whose inherited save or delete it reaches, and the entities they write);
    2. otherwise, for an endpoint with above-median load, prefer C2;
    3. otherwise, keep the starting parent's placement.
Then each class: an entity or repository that requests write goes with the services whose
endpoints write it, weighted by traffic; any other class to the service with the highest traffic
share among the endpoints that reach it. Superclasses are left out: they follow their
subclasses (DECISIONS 2).

A parent's placement, inside C3, is the C3 service holding most of the node's service-mates in
that parent, or a new service when it has none. Works whichever parent C3 starts from.
"""
import statistics
from collections import Counter, defaultdict

from analysis.graphs import labels
from analysis.metrics import saved

PARENTS = ("C1", "C2")


def mates(m, node):
    return {n for n, s in m.items() if s == m[node]} - {node}


def placement(c3, parent, node):
    """The C3 service holding most of node's service-mates in parent. When it has none there,
    a service of its own: where it is if it is already alone in C3, else "new"."""
    found = Counter(c3[n] for n in mates(parent, node) if n in c3)
    if found:
        return max(sorted(found, key=str), key=found.get)
    return c3[node] if not mates(c3, node) else "new"


def write_paths(con):
    """{endpoint: {the repositories and entities its writes go through}}."""
    parent = dict(con.execute("SELECT node_id, parent_class FROM node"))
    writes = defaultdict(set)                    # a writing node -> the entities it writes
    for src, entity in con.execute("SELECT src_node, dst_node FROM edge_fact WHERE measure = 'persist_write'"):
        writes[src].add(entity)
    via = defaultdict(set)                       # a method -> the writing nodes it calls
    for src, dst in con.execute("SELECT src_node, dst_node FROM edge_fact WHERE edge_type = 'calls'"):
        if dst in writes:
            via[src].add(dst)
    paths = defaultdict(set)
    for endpoint, method in con.execute("SELECT endpoint, node_id FROM endpoint_reach WHERE unit_level = 'method'"):
        for w in via.get(method, ()):
            paths[endpoint] |= {parent.get(w, w)} | writes[w]
    return paths


def suggestions(con, c3, start, load):
    """[{node, requests, rule, to, status}] for the nodes C1 and C2 place differently, in the
    order the memo works through them. to is the target C3 service's id, or "new"."""
    parents = {d: saved(con, d) for d in PARENTS}
    other = "C2" if start == "C1" else "C1"
    name_of = labels(con)
    node_type = dict(con.execute("SELECT node_id, node_type FROM node"))
    paths = write_paths(con)
    median = statistics.median(load.values())
    supers = {d for d, in con.execute("SELECT dst_node FROM edge_fact WHERE edge_type = 'extends'")}
    reach = defaultdict(set)                     # class -> the endpoints whose requests reach it
    for endpoint, node in con.execute("SELECT endpoint, node_id FROM endpoint_reach WHERE unit_level = 'class'"):
        reach[node].add(endpoint)

    def local(m, node):
        return all(m.get(n, m[node]) == m[node] for n in paths[node])

    def busiest(endpoints):                      # the C3 service carrying most of their traffic
        found = Counter()
        for e in endpoints:
            found[c3[e]] += load.get(e, 0)
        return max(sorted(found, key=str), key=found.get) if found else None

    rows = []
    differ = [n for n in c3 if mates(parents["C1"], n) != mates(parents["C2"], n)]
    for n in sorted((n for n in differ if node_type[n] == "endpoint"), key=lambda e: -load.get(e, 0)):
        if paths[n] and local(parents[start], n) != local(parents[other], n):
            chosen = start if local(parents[start], n) else other
            rule = f"1. keep writes local ({chosen} keeps its write path in one service)"
        elif load.get(n, 0) > median:
            chosen, rule = "C2", f"2. above-median traffic ({load[n]} > {median:g}), so C2"
        else:
            chosen, rule = start, f"3. keep the starting parent ({start})"
        rows.append((n, rule, placement(c3, parents[chosen], n)))
    for n in sorted((n for n in differ if node_type[n] != "endpoint" and n not in supers), key=name_of.get):
        writers = [e for e in load if n in paths[e]]
        if writers:
            rows.append((n, "written: with the services whose endpoints write it", busiest(writers)))
        elif reach[n]:
            rows.append((n, "class: the service with the highest traffic share", busiest(reach[n] & load.keys())))

    out = []
    for n, rule, target in rows:
        status = "no move needed" if target == c3[n] else "suggested"
        out.append({"node": name_of[n], "requests": load.get(n), "rule": rule,
                    "to": "" if target == c3[n] else target, "status": status})
    return out
