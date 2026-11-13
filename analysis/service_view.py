"""What it would take to build one service of a decomposition (DECISIONS 34).

For a service of C0, C1, C2 or C3:
    members   its endpoints, with their requests in the latest load-test run, and its classes
    api       the calls into it from other services: its remote interface
    clients   the calls from it into other services
    data      the tables (and queues) its members map, read, write, publish to or consume
              from; a table another service also uses is shared

A call crosses services by the same rule as the runtime estimate: a controller's method
belongs to the endpoints that reach it, any other method to its class (analysis.graphs.owners).
Every static call counts, whether or not the load test ran it. It is the build sheet for
deploying Cargo Tracking's C3, and the app shows the same view.

Usage: python -m analysis.service_view data/project.db C1              (every service of C1)
       python -m analysis.service_view data/project.db C2 PetValidator (the service holding it)
"""
import sys
from collections import defaultdict

from analysis.graphs import labels, owners
from analysis.metrics import saved
from loader.db import connect

HOW = {"maps_table": "mapped", "persist_read": "read", "persist_write": "written",
       "publishes": "sent", "subscribes": "consumed"}


def short(node_id, name_of):
    """Class.method(Param, int) for a method; the short name otherwise."""
    if "::" not in node_id:
        return name_of.get(node_id, node_id)
    cls, method = node_id.split("::", 1)
    name, params = method[:-1].split("(", 1)
    simple = cls.rsplit(".", 1)[-1]
    params = ", ".join(p.rsplit(".", 1)[-1] for p in params.split(",") if p)
    return f"{simple}.{simple if name == cls else name}({params})"


def members(con, membership, service):
    """([(endpoint, requests)], [class]) of one service, requests from the latest run."""
    node_type = dict(con.execute("SELECT node_id, node_type FROM node"))
    load = dict(con.execute("SELECT endpoint, SUM(num_requests) FROM endpoint_load WHERE run_id = "
                            "(SELECT MAX(run_id) FROM endpoint_load) GROUP BY endpoint"))
    inside = sorted(n for n, s in membership.items() if s == service)
    return ([(n, load.get(n, 0)) for n in inside if node_type[n] == "endpoint"],
            [n for n in inside if node_type[n] != "endpoint"])


def crossing_calls(con, membership):
    """Every call between services: (caller service, callee service, caller, callee, call sites).
    A method shared by endpoints in several services counts once from each."""
    own = owners(con)
    found = set()
    for src, dst, sites in con.execute("SELECT src_node, dst_node, value FROM edge_fact WHERE edge_type = 'calls'"):
        for a in own.get(src, [src]):
            for b in own.get(dst, [dst]):
                if a in membership and b in membership and membership[a] != membership[b]:
                    found.add((membership[a], membership[b], src, dst, sites))
    return sorted(found, key=str)


def api(con, membership, service):
    """The calls into this service, by callee."""
    return sorted((c for c in crossing_calls(con, membership) if c[1] == service), key=lambda c: (c[3], c[2]))


def clients(con, membership, service):
    """The calls from this service, by the service called and callee."""
    return sorted((c for c in crossing_calls(con, membership) if c[0] == service), key=lambda c: (str(c[1]), c[3]))


def data(con, membership, service):
    """{table or queue: {service: {how: {members}}}} for those this service uses; more than
    one service means it is shared. A read or write of an entity counts for its tables."""
    own = owners(con)
    rows = con.execute("SELECT src_node, dst_node, measure, edge_type FROM edge_fact "
                       "WHERE edge_type IN ('persists', 'publishes', 'subscribes')").fetchall()
    tables = defaultdict(set)                    # entity -> the tables it maps
    for entity, table, measure, _ in rows:
        if measure == "maps_table":
            tables[entity].add(table)
    use = defaultdict(lambda: defaultdict(lambda: defaultdict(set)))
    for src, dst, measure, edge_type in rows:
        how = HOW.get(measure) or HOW[edge_type]
        for target in (tables[dst] if how in ("read", "written") else [dst]):
            for node in own.get(src, [src]):
                if node in membership:
                    use[target][membership[node]][how].add(node)
    return {t: u for t, u in sorted(use.items()) if service in u}


def service_name(con, decomp_id, service, membership, name_of):
    """C0's service name; otherwise the service's id and its first entity, class or endpoint."""
    label = con.execute("SELECT label FROM cluster WHERE decomp_id = ? AND cluster_id = ?",
                        (decomp_id, str(service))).fetchone()
    if label and label[0]:
        return label[0].removeprefix("service:")
    rank = {"entity": 0, "class": 1, "endpoint": 2}
    node_type = dict(con.execute("SELECT node_id, node_type FROM node"))
    first = min((rank[node_type[n]], name_of[n]) for n, s in membership.items() if s == service)[1]
    return f"service {service} ({first})"


def show(con, decomp_id, service, membership, name_of):
    name = lambda s: service_name(con, decomp_id, s, membership, name_of)
    endpoints, classes = members(con, membership, service)
    print(f"\n=== {decomp_id}, {name(service)}: {len(endpoints)} endpoints "
          f"({sum(n for _, n in endpoints)} requests), {len(classes)} classes")
    print("Members")
    print("".join(f"  {name_of[e]} ({n} requests)\n" for e, n in endpoints) +
          "".join(f"  {name_of[c]}\n" for c in classes), end="")
    print("API it provides (calls into it from other services)")
    calls = api(con, membership, service)
    for s, _, caller, callee, sites in calls:
        print(f"  {short(callee, name_of)}  <-  {short(caller, name_of)} in {name(s)} (call sites: {sites:.0f})")
    if not calls:
        print("  (none)")
    print("Clients it needs (calls from it into other services)")
    calls = clients(con, membership, service)
    for _, s, caller, callee, _ in calls:
        print(f"  {short(callee, name_of)} in {name(s)}  <-  {short(caller, name_of)}")
    if not calls:
        print("  (none)")
    print("Data")
    used = data(con, membership, service)
    for target, use in used.items():
        here = "; ".join(f"{how} by {', '.join(short(m, name_of) for m in sorted(ms))}"
                         for how, ms in sorted(use[service].items()))
        others = [f"{name(s)} ({', '.join(sorted(u))})" for s, u in use.items() if s != service]
        print(f"  {target.split(':', 1)[1]}: {here}" + (f"  SHARED with {'; '.join(others)}" if others else ""))
    if not used:
        print("  (none)")


def main(db_path, decomp_id, member=None):
    con = connect(db_path)
    membership = saved(con, decomp_id)
    if not membership:
        sys.exit(f"no decomposition {decomp_id!r} in {db_path}")
    name_of = labels(con)
    node_of = {k: n for n, k in name_of.items()}
    if member and member not in node_of:
        sys.exit(f"unknown node {member!r}")
    services = [membership[node_of[member]]] if member else sorted(set(membership.values()), key=int)
    for service in services:
        show(con, decomp_id, service, membership, name_of)


if __name__ == "__main__":
    main(*sys.argv[1:4])
