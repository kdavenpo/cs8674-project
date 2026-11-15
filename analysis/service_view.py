"""What it would take to build one service of a decomposition (DECISIONS 34).

For a service of C0, C1, C2 or C3:
    members   its endpoints, with their requests in the latest load-test run, and its classes
    api       the calls into it from other services: its remote interface
    clients   the calls from it into other services
    data      the tables (and queues) its members map, read, write, publish to or consume
              from; a table another service also uses is shared

A call crosses services by the same rule as the runtime estimate: a controller's method
belongs to the endpoints that reach it, any other method to its class (analysis.graphs.owners),
and a call to a data object's method or a constructor never crosses (DECISIONS 45).
Every static call counts, whether or not the load test ran it. It is the build sheet for
deploying Cargo Tracking's C3, and the app shows the same view.

build_spec writes all of this, for every service, as one Markdown file with fixed conventions
for splitting the code (DECISIONS 46): instructions a developer, or Claude, can follow.

Usage: python -m analysis.service_view data/project.db C1              (every service of C1)
       python -m analysis.service_view data/project.db C2 PetValidator (the service holding it)
       python -m analysis.service_view data/project.db C3 --spec docs/build_spec_C3.md
"""
import sys
from collections import defaultdict
from datetime import date

from analysis.graphs import controllers, data_objects, labels, methods, owners, stays_local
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
    A method shared by endpoints in several services counts once from each. Calls that stay
    in-process (a data object's method, a constructor) are left out, as in analysis.runtime."""
    own, parent, data = owners(con), methods(con), data_objects(con)
    found = set()
    # A message through a queue is not an API call; the queue shows under Data (DECISIONS 49).
    for src, dst, sites in con.execute("SELECT src_node, dst_node, value FROM edge_fact "
                                       "WHERE edge_type = 'calls' AND measure <> 'via_queue'"):
        if stays_local(dst, parent, data):
            continue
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


def needed_classes(con, membership):
    """{class: {service}} for the classes code in another service names: a type it uses, a
    field's type, a superclass, or a parameter of a method it calls there. Each is needed by
    its own service and by those listed, so it goes into the shared library."""
    own = owners(con)
    home = lambda node: {membership[n] for n in own.get(node, [node]) if n in membership}
    found = defaultdict(set)
    named = con.execute("SELECT src_node, dst_node FROM edge_fact WHERE edge_type IN ('uses', 'references', 'extends')")
    for src, dst in named:
        if dst in membership:
            found[dst] |= home(src) - {membership[dst]}
    for caller_service, _, _, callee, _ in crossing_calls(con, membership):
        for param in callee.partition("(")[2][:-1].split(","):
            if param in membership and membership[param] != caller_service:
                found[param].add(caller_service)
    found = {c: users | {membership[c]} for c, users in found.items() if users}
    # what a shared class names must be shared too (its superclass, its fields' types)
    edges = con.execute("SELECT src_node, dst_node FROM edge_fact WHERE edge_type IN ('references', 'extends')").fetchall()
    grew = True
    while grew:
        grew = False
        for src, dst in edges:
            if src in found and dst in membership and not found[src] <= found.get(dst, set()):
                found[dst] = found.get(dst, {membership[dst]}) | found[src]
                grew = True
    return dict(sorted(found.items()))


CONVENTIONS = """\
## Conventions (fixed; DECISIONS 46)

Follow these exactly, so the split is the same whoever makes it and the measured latency reflects
the boundaries, not how each call happened to be written.

1. **One Spring Boot application per service** below, each in its own module, copied from the
   starting code with package names unchanged. Copy only what the service lists.
2. **Controllers.** A controller is copied into every service that holds one of its endpoints,
   keeping only the methods listed for that service (handlers, hooks and helpers they reach).
3. **Shared library.** The classes under "Shared library" go into one module, `shared`, that every
   service depends on; they are not copied into a service. Entity scanning includes its packages.
4. **Calls between services become HTTP calls.** The called service exposes each method under
   "Called by other services" as `POST /internal/<Class>/<method>` taking its arguments as a JSON
   array and returning the result as JSON. The calling service gets one client class per service it
   calls (Spring `RestClient`) with the same method signatures, so the calling code is unchanged
   except for which bean it injects.
5. **Data.** All services use the one external database, as now, and its schema is created once,
   outside the services. A service uses only the repositories it lists; another service's tables
   are reached through that service's API, even though the database is shared. Queues go to one
   ActiveMQ container that every service uses.
6. **Data objects stay local.** Entities and their superclasses are in the shared library, so a
   call to one of their methods is an ordinary call, never an HTTP call (DECISIONS 45). A method
   exposed under `/internal` returns its result fully loaded (no lazy collections) and runs in its
   own transaction; a write that was one transaction and now spans services is recorded under
   Deviations.
7. **Resources.** Each service gets the templates, static files and messages its controllers use,
   and its own `application.properties`.
8. **Request ID** (DECISIONS 37). A servlet filter in every service gives each external request an
   `X-Request-ID` (or keeps the one it receives); the clients pass it on, and each access-log
   pattern records it.
9. **Deployment.** Docker Compose, one container per service, with the resource limits of the
   starting system; any other classes (configuration, the application class) go into every service
   that needs them.
10. **Check.** Before and after the split, every endpoint of the starting system returns the same
   status and body for the same request (the load test's scenario). Record any difference.
11. **Change nothing else.** List every departure from these conventions under "Deviations" at the end.
"""


def build_spec(con, decomp_id, membership, note=""):
    """The build instructions for a decomposition as Markdown: the conventions, then each service
    (endpoints, controller methods, classes, the methods it must expose, the calls it makes, its
    data and the shared classes it needs), then the shared library."""
    name_of = labels(con)
    name = lambda s: service_name(con, decomp_id, s, membership, name_of)
    fqn = lambda n: n.removeprefix("endpoint:")
    # a call to an inherited method is recorded against the receiver's class (DECISIONS 3)
    method = lambda n: short(n, name_of) + ("" if "::" in n else " (an inherited method: see the caller)")
    parent, split = methods(con), controllers(con)
    handler = dict(con.execute("SELECT node_id, parent_class FROM node WHERE node_type = 'endpoint'"))
    own = owners(con)
    shared = needed_classes(con, membership)
    services = sorted(set(membership.values()), key=lambda s: (len(str(s)), str(s)))
    out = [f"# Build spec: {decomp_id}{note}", "",
           f"Generated {date.today()} from the project database. {len(services)} services; "
           f"{len(shared)} classes in the shared library.", "", CONVENTIONS]
    for service in services:
        endpoints, classes = members(con, membership, service)
        out += [f"## {name(service)}", "", "**Endpoints** (requests in the load test)", ""]
        out += [f"- `{name_of[e]}` ({n:,})" for e, n in endpoints] or ["- none"]
        kept = defaultdict(list)                 # controller -> its methods this service keeps
        for m, c in parent.items():
            if c in split and set(own.get(m, [])) & {e for e, _ in endpoints}:
                kept[c].append(m)
        for e, _ in endpoints:
            kept.setdefault(handler[e], [])
        if kept:
            out += ["", "**Controllers** (keep only these methods)", ""]
            for c, ms in sorted(kept.items()):
                out += [f"- `{c}`"] + [f"  - `{short(m, name_of)}`" for m in sorted(ms)]
        here = [c for c in classes if c not in shared]
        out += ["", "**Classes**", ""] + ([f"- `{fqn(c)}`" for c in here] or ["- none"])
        uses = [c for c, users in shared.items() if service in users]
        if uses:
            out += ["", "**From the shared library**", ""] + [f"- `{c}`" for c in uses]
        out += ["", "**Called by other services** (expose under `/internal`)", ""]
        out += [f"- `{method(callee)}` from `{short(caller, name_of)}` in {name(s)}"
                for s, _, caller, callee, _ in api(con, membership, service)] or ["- none"]
        out += ["", "**Calls to other services** (one client per service)", ""]
        out += [f"- `{method(callee)}` in {name(s)}, from `{short(caller, name_of)}`"
                for _, s, caller, callee, _ in clients(con, membership, service)] or ["- none"]
        out += ["", "**Data**", ""]
        for target, use in data(con, membership, service).items():
            how = ", ".join(sorted(use[service]))
            others = "; ".join(f"{name(s)} ({', '.join(sorted(u))})" for s, u in use.items() if s != service)
            out.append(f"- `{target.split(':', 1)[1]}`: {how}" + (f" — **shared** with {others}" if others else ""))
        if out[-1] == "":
            out.append("- none")
        out.append("")
    out += ["## Shared library", ""]
    out += [f"- `{c}` (from {name(membership[c])}; also needed by "
            f"{', '.join(name(s) for s in sorted(users - {membership[c]}, key=str))})"
            for c, users in shared.items()] or ["- none"]
    out += ["", "## Deviations", "", "- none yet", ""]
    return "\n".join(out)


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


def main(db_path, decomp_id, member=None, spec_path=None):
    con = connect(db_path)
    membership = saved(con, decomp_id)
    if not membership:
        sys.exit(f"no decomposition {decomp_id!r} in {db_path}")
    if member == "--spec":
        with open(spec_path, "w", encoding="utf-8") as f:
            f.write(build_spec(con, decomp_id, membership))
        print(f"Wrote {spec_path}")
        return
    name_of = labels(con)
    node_of = {k: n for n, k in name_of.items()}
    if member and member not in node_of:
        sys.exit(f"unknown node {member!r}")
    services = [membership[node_of[member]]] if member else sorted(set(membership.values()), key=int)
    for service in services:
        show(con, decomp_id, service, membership, name_of)


if __name__ == "__main__":
    main(*sys.argv[1:5])
