"""Build the static and dynamic graphs from the project database (DECISIONS 27, 29).

Both graphs share one node set: every endpoint, and every analyzed class (node_type 'class'
or 'entity') except the controllers, whose place their endpoints take. Edges are undirected
pairs with a weight; weights are computed here, never stored (schema note on edge_fact).

    static_graph(con)           Filippone et al.'s edge-type weights (memo §3)
    dynamic_graph(con, run_id)  traffic-weighted co-reach (design §7)
    reached(con, run_id)        the nodes the run's requests reach, and by which endpoints
"""
from collections import Counter, defaultdict
from itertools import combinations

# Filippone et al.: the weight of a pair is the sum of the weights of the edge types
# present between them; how many of each is ignored.
FILIPPONE = {"persists": 1.0, "calls": 0.8, "uses": 0.6, "references": 0.2, "extends": 0.0}


def controllers(con):
    """{controller class: [its endpoints]}."""
    found = defaultdict(list)
    for endpoint, controller in con.execute(
            "SELECT node_id, parent_class FROM node WHERE node_type = 'endpoint' ORDER BY node_id"):
        found[controller].append(endpoint)
    return found


def methods(con):
    """{method: its class}."""
    return dict(con.execute("SELECT node_id, parent_class FROM node WHERE node_type = 'method'"))


def data_objects(con):
    """The data objects and the classes they extend: entities, embeddables, mapped superclasses,
    enums, records and the classes a project marks as data (DECISIONS 52), the classes
    compiled into several services (DECISIONS 53), and the stateless classes, such as DTOs and
    assemblers (DECISIONS 60). They travel with a request or ship in each
    service (in a deployed split, a shared library), so a call to one of their methods stays
    in-process whatever the boundaries (DECISIONS 45)."""
    found = {n for n, in con.execute("SELECT node_id FROM node WHERE node_type = 'entity'")}
    found |= {n for n, in con.execute(
        "SELECT target_id FROM annotation WHERE kind IN ('data_object', 'shared', 'stateless')")}
    extends = con.execute("SELECT src_node, dst_node FROM edge_fact WHERE edge_type = 'extends'").fetchall()
    while new := {dst for src, dst in extends if src in found} - found:
        found |= new
    return found


def stays_local(callee, parent, data):
    """True for a call that never crosses services: to a data object's method, or to a
    constructor (creating an object needs its class, not a call; DECISIONS 45). parent is
    methods(con), data is data_objects(con); a callee recorded as a class (an inherited method,
    DECISIONS 3) is judged by that class."""
    cls = parent.get(callee, callee)
    return cls in data or callee.partition("::")[2].split("(")[0] == cls


# The provenance the loader gives a call that reaches an implementation of an interface call.
IMPLEMENTATION = "DECISIONS 25"


def signature(method):
    """A method's name and parameters, without its class: find(TrackingId)."""
    return method.partition("::")[2]


def counted_calls(con):
    """[(caller method, callee method, call sites)]: the calls that would cross services if their
    two ends were split. A message through a queue is not waited for (DECISIONS 33, 49); a call
    that stays in-process whatever the boundaries is left out (DECISIONS 45, 52, 53, 60); and a
    call through an interface is one call, at the implementation it runs: when the extractor
    found one (DECISIONS 25), the interface's own target is not counted again (DECISIONS 58).
    The runtime estimate and the service view both use this list (DECISIONS 62)."""
    parent, data = methods(con), data_objects(con)
    rows = con.execute("SELECT src_node, dst_node, value, provenance FROM edge_fact "
                       "WHERE edge_type = 'calls' AND measure <> 'via_queue'").fetchall()
    through = {(a, signature(b)) for a, b, _, rule in rows if rule.startswith(IMPLEMENTATION)}
    return [(a, b, sites) for a, b, sites, rule in rows
            if not stays_local(b, parent, data)
            and (rule.startswith(IMPLEMENTATION) or (a, signature(b)) not in through)]


def graph_nodes(con):
    """Every endpoint and every analyzed class except the controllers, sorted."""
    split = controllers(con)
    classes = [r[0] for r in con.execute(
        "SELECT node_id FROM node WHERE node_type IN ('class', 'entity')")]
    return sorted([c for c in classes if c not in split]
                  + [e for endpoints in split.values() for e in endpoints])


def owners(con):
    """{method or class: [the graph nodes it belongs to]}; anything not listed belongs to itself.

    A method belongs to its class, except a controller's method, which belongs to every
    endpoint of its controller that reaches it (its handler, hooks and helpers; DECISIONS 11,
    57). A controller class belongs to all its endpoints.
    """
    parent = methods(con)
    split = controllers(con)
    reached = defaultdict(list)
    for endpoint, method in con.execute(
            "SELECT endpoint, node_id FROM endpoint_reach WHERE unit_level = 'method' ORDER BY endpoint"):
        # only its own controller's endpoints: another service's request that calls this one
        # over HTTP reaches it too, but runs it in this service, as this endpoint (DECISIONS 57)
        if endpoint in split.get(parent.get(method), ()):
            reached[method].append(endpoint)
    # A helper shared by several endpoints belongs to each of them, so its edges count for each.
    found = {m: reached[m] if c in split else [c] for m, c in parent.items()}
    found.update(split)
    return found


def labels(con):
    """{node: its name as printed}: endpoint and class names, with the service added when two
    classes share a name: Vet (clinic-core), Vet (vets)."""
    rows = con.execute("SELECT node_id, node_type, name, parent_service FROM node "
                       "WHERE node_type IN ('endpoint', 'class', 'entity')").fetchall()
    shared = {n for n, k in Counter(name for _, t, name, _ in rows if t != "endpoint").items() if k > 1}
    return {n: f"{name} ({service.removeprefix('service:')})" if t != "endpoint" and name in shared else name
            for n, t, name, service in rows}


def pair(a, b):
    """An undirected pair as a sorted tuple."""
    return (a, b) if a < b else (b, a)


def static_graph(con, weights=FILIPPONE):
    """Return (nodes, {pair: weight}) for the static signal.

    Each end of an edge is moved to the nodes it belongs to (owners). Calls inside one
    controller are left out: each endpoint takes the controller's shared methods with it.
    Edges to tables are not node pairs; instead two classes that map the same table get a
    persists edge (DECISIONS 10). Pairs whose weight is 0 (extends only) are left out.
    """
    nodes = graph_nodes(con)
    known = set(nodes)
    owner = owners(con)
    parent = methods(con)
    split = controllers(con)

    types = defaultdict(set)        # pair -> the edge types present between them
    tables = defaultdict(set)       # table -> the classes that map it
    for src, dst, edge_type, measure in con.execute(
            "SELECT src_node, dst_node, edge_type, measure FROM edge_fact WHERE signal = 'static'"):
        if measure == "maps_table":
            tables[dst].add(src)
            continue
        if parent.get(src) in split and parent.get(src) == parent.get(dst):
            continue                # a call inside one controller (see docstring)
        for a in owner.get(src, [src]):
            for b in owner.get(dst, [dst]):
                if a != b and a in known and b in known:
                    types[pair(a, b)].add(edge_type)

    for classes in tables.values():
        for a, b in combinations(sorted(classes), 2):
            types[pair(a, b)].add("persists")

    # summed in a fixed order, so the weights are the same to the last bit on every run
    edges = {p: sum(weights[t] for t in sorted(present)) for p, present in types.items()}
    return nodes, {p: w for p, w in edges.items() if w > 0}


def load_of(con, run_id):
    """{endpoint: requests from outside in the run}."""
    load = dict(con.execute(
        "SELECT endpoint, SUM(num_requests) FROM endpoint_load WHERE run_id = ? GROUP BY endpoint",
        (run_id,)))
    if not load:
        raise ValueError(f"no endpoint_load rows for run {run_id!r}")
    return load


def reached(con, run_id):
    """{node: the endpoints with traffic whose requests reach it}, for the graph nodes the run reached.

    An endpoint with traffic is reached by itself; an endpoint another service calls is reached
    by the endpoints whose requests made the calls (endpoint_call, DECISIONS 54); a class by the
    endpoints whose reach includes it. A node not in the result had no traffic in the run, so the
    dynamic graph says nothing about it (DECISIONS 56).
    """
    known = set(graph_nodes(con))
    load = load_of(con, run_id)
    found = defaultdict(set)
    for endpoint, node in con.execute(
            "SELECT endpoint, node_id FROM endpoint_reach WHERE unit_level = 'class'"):
        if node in known and endpoint in load:
            found[node].add(endpoint)
    for endpoint in known & load.keys():
        found[endpoint].add(endpoint)
    for caller, callee in con.execute(
            "SELECT caller_endpoint, callee_endpoint FROM endpoint_call WHERE run_id = ?", (run_id,)):
        if callee in known and caller in load:
            found[callee].add(caller)
    return dict(found)


def dynamic_graph(con, run_id):
    """Return (nodes, {pair: weight}) for the dynamic signal of one run.

    The weight of a pair is the traffic of the endpoints that reach both nodes divided by
    the traffic of the endpoints that reach either: 1 when the same requests always touch
    both, near 0 when they rarely share a request (reached, for which endpoints reach a node).
    """
    nodes = graph_nodes(con)
    load = load_of(con, run_id)
    reached_by = reached(con, run_id)

    edges = {}
    for a, b in combinations(sorted(reached_by), 2):
        both = reached_by[a] & reached_by[b]
        if both:
            either = reached_by[a] | reached_by[b]
            edges[(a, b)] = sum(load[e] for e in both) / sum(load[e] for e in either)
    return nodes, edges
