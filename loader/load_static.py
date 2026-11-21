"""
Load the static facts (loader.extract_bytecode's output) into the project database.

The rules applied here are fixed in the freeze memo of 2026-10-18, section 5 and its addenda, as
made general in DECISIONS 25: every fact comes from the compiled classes, so the same rules run
on any Spring + JPA system.

Use from the repo root:
    python -m loader.load_static data/static/2026-11-07/facts.json data/project.db [markers.txt]

markers.txt is optional: the project's own data-object markers (DECISIONS 52), one fully
qualified annotation or type per line; # starts a comment.

"""
import json
import re
import sys
from collections import Counter, defaultdict, deque
from os.path import commonprefix
from pathlib import Path

from loader.db import connect
from loader.http import load_http
from loader.mappings import handlers
from loader.messaging import load_messaging

# Constants

# Memo 5.2: application, configuration and native-hint classes are not nodes. Stated as a rule,
# so it carries to other Spring systems.
INFRASTRUCTURE = {"SpringBootApplication", "Configuration", "ConfigurationProperties"}
NATIVE_HINTS = "org.springframework.aot.hint.RuntimeHintsRegistrar"

# Spring Data interfaces live here; a repository is an analyzed interface that extends one.
SPRING_DATA = "org.springframework.data."

# A call that reaches one of Spring Data's own save... or delete... methods writes;
# every other repository method reads (DECISIONS 25).
WRITE_CALL = re.compile(r"(save|delete)\w*$")

# Cascade types that carry a write on to the associated entity (design: Database tables)
CASCADE = re.compile(r"CascadeType;\.(?:ALL|PERSIST|MERGE)\b")

# Methods Spring runs before every handler in the same controller.
HOOKS = {"ModelAttribute", "InitBinder"}

# A Spring formatter converts one type: implements Formatter<PetType>
FORMATTER = "org.springframework.format.Formatter"


EDGE = ("INSERT INTO edge_fact (src_node, dst_node, edge_type, signal, unit_level, measure, value, provenance) "
        "VALUES (?, ?, ?, 'static', ?, ?, ?, ?)")


def read_facts(path):
    with open(path, encoding="utf-8") as f:
        return json.load(f)["classes"]


def simple(annotation):
    return annotation["type"].rsplit(".", 1)[-1]


def has(item, names):
    """True if the class, field or method carries an annotation with one of these simple names."""
    return any(simple(a) in names for a in item["annotations"])


def key(m):
    """A method's name and parameters, which identify it within its class."""
    return m["name"], tuple(m["parameters"])


def is_infrastructure(c):
    """True for an application, configuration or native-hint class (memo 5.2)."""
    return has(c, INFRASTRUCTURE) or NATIVE_HINTS in c["interfaces"]


def package(name):
    return name.split(".")[:-1]


def analyzed(facts):
    """The classes that are nodes: every compiled class but the infrastructure and the classes
    nested in it (a configuration's record of settings), by name.

    A class compiled into several services (a contract both keep) is one node, placed in the
    service whose own classes share most of its package: com.pathfinder.api goes with
    com.pathfinder.internal (DECISIONS 53).
    """
    left_out = {c["name"] for c in facts if is_infrastructure(c)}
    copies = defaultdict(list)
    for c in facts:
        if c["name"] not in left_out and c["name"].split("$")[0] not in left_out:
            copies[c["name"]].append(c)
    own = defaultdict(list)
    for name, cs in copies.items():
        if len(cs) == 1:
            own[cs[0]["service"]].append(package(name))
    def fit(c):
        return max((len(commonprefix([package(c["name"]), p])) for p in own[c["service"]]), default=0)
    return {name: max(cs, key=fit) for name, cs in copies.items()}


def shared(facts):
    """The classes compiled into more than one service: {name: [the services]} (DECISIONS 53)."""
    services = defaultdict(set)
    for c in facts:
        services[c["name"]].add(c["service"])
    return {name: sorted(s) for name, s in services.items() if len(s) > 1}


def entities(classes):
    return {n for n, c in classes.items() if has(c, {"Entity"})}


def read_markers(path):
    """The project's own data-object markers: one fully qualified type per line, # for comments."""
    if not path:
        return set()
    with open(path, encoding="utf-8") as f:
        return {line.split("#")[0].strip() for line in f} - {""}


def data_kind(c, classes, markers=frozenset()):
    """What kind of data object a class is (DECISIONS 52), or None: a JPA entity, embeddable or
    mapped superclass, an enum, a record, or a class the project marks as data (DDDSample's
    ValueObject), by an annotation or a type it extends or implements, however far up.
    Their methods run where the data is, never remotely."""
    for annotation, kind in (("Entity", "entity"), ("Embeddable", "embeddable"), ("MappedSuperclass", "mapped superclass")):
        if has(c, {annotation}):
            return kind
    if c["superclass"] in ("java.lang.Enum", "java.lang.Record"):
        return c["superclass"].removeprefix("java.lang.").lower()
    if markers & {a["type"] for a in c["annotations"]}:
        return "marked"
    if any(markers & ({t["superclass"]} | set(t["interfaces"])) for t in [c] + ancestors(c, classes)):
        return "marked"
    return None


def load_nodes(con, facts, markers=frozenset()):
    """Add service, class and method nodes; mark the data objects (DECISIONS 52) and the classes
    compiled into several services (DECISIONS 53)."""
    classes = analyzed(facts)
    copies = shared(facts)
    for service in sorted({c["service"] for c in classes.values()}):
        con.execute("INSERT INTO node (node_id, node_type, name) VALUES (?, 'service', ?)",
                    (f"service:{service}", service))

    # A class is its own parent_class, so rolling methods up to classes is a GROUP BY.
    for name, c in classes.items():
        node_type = "entity" if has(c, {"Entity"}) else "class"
        con.execute(
            "INSERT INTO node (node_id, node_type, name, fqn, parent_class, parent_service) "
            "VALUES (?, ?, ?, ?, ?, ?)",
            (name, node_type, name.rsplit(".", 1)[-1], name, name, f"service:{c['service']}"))
        if kind := data_kind(c, classes, markers):
            con.execute("INSERT INTO annotation (target_type, target_id, kind, label, rationale, source) "
                        "VALUES ('node', ?, 'data_object', ?, 'DECISIONS 52', 'computed')", (name, kind))
        if name in copies:
            con.execute("INSERT INTO annotation (target_type, target_id, kind, label, rationale, source) "
                        "VALUES ('node', ?, 'shared', ?, 'DECISIONS 53', 'computed')", (name, ", ".join(copies[name])))
        # Memo 5.4 and DECISIONS 3: the methods written in the class, and those it inherits
        # from an analyzed supertype, which a call through this class counts against.
        for method_id, m_name in [(m["id"], m["name"]) for m in c["methods"]] + [
                (i, m["name"]) for i, m in inherited(c, classes).items()]:
            con.execute(
                "INSERT INTO node (node_id, node_type, name, fqn, parent_class, parent_service) "
                "VALUES (?, 'method', ?, ?, ?, ?)",
                (method_id, m_name, method_id, name, f"service:{c['service']}"))


def supertypes(c, classes):
    """The analyzed superclass and interfaces of c, nearest first."""
    direct = ([c["superclass"]] if c["superclass"] else []) + c["interfaces"]
    return [classes[t] for t in direct if t in classes]


def ancestors(c, classes):
    """Every analyzed supertype of c, nearest first, each once."""
    found, todo = {}, supertypes(c, classes)
    while todo:
        s = todo.pop(0)
        if s["name"] not in found:
            found[s["name"]] = s
            todo += supertypes(s, classes)
    return list(found.values())


def inherited(c, classes):
    """The methods c inherits from its analyzed supertypes: {c::name(params): the declaring
    method}. Constructors are not inherited; a method c or a nearer supertype declares hides it."""
    found, seen = {}, {key(m) for m in c["methods"]}
    for s in ancestors(c, classes):
        for m in s["methods"]:
            if m["name"] != "<init>" and key(m) not in seen:
                seen.add(key(m))
                found[f"{c['name']}::{m['name']}({','.join(m['parameters'])})"] = m
    return found


def declared(cls, name, params, classes):
    """The method a call reaches when it names cls: declared in cls or the nearest analyzed
    supertype that declares it. None when only an unanalyzed type declares it (Spring Data's save)."""
    c = classes[cls]
    return next((m for s in [c] + ancestors(c, classes) for m in s["methods"]
                 if key(m) == (name, tuple(params))), None)


def implementers(classes):
    """Each analyzed interface mapped to the analyzed classes and interfaces below it."""
    below = defaultdict(set)
    for c in classes.values():
        for s in ancestors(c, classes):
            if s["kind"] == "interface":
                below[s["name"]].add(c["name"])
    return below


def targets(call, classes, below, service):
    """The nodes one call counts against, with the rule that placed it.

    - A method the receiver's class declares: that method.
    - A method it inherits from an analyzed supertype: the receiver's own node for that
      method (DECISIONS 3), not the declaring class's, which the receiver hides.
    - A method it inherits from outside the analyzed classes, such as Spring Data's save:
      the receiver's class (memo 5.3).
    - A call to an interface also reaches each analyzed class or interface below it that
      declares the method, such as a default store() that calls save (DECISIONS 25), in the
      caller's service only: another service's implementation runs there, not in this process
      (DECISIONS 53).
    """
    receiver, name, params, *_ = call
    m = declared(receiver, name, params, classes)
    if m and m["id"].startswith(receiver + "::"):
        found = [(m["id"], "declared")]
    elif m:                                 # inherited from an analyzed supertype
        found = [(f"{receiver}::{name}({','.join(params)})", "DECISIONS 3: receiver's class")]
    else:                                   # inherited from outside, such as Spring Data's save
        found = [(receiver, "memo 5.3: inherited from outside the analyzed classes")]
    if classes[receiver]["kind"] == "interface":
        for sub in sorted(s for s in below[receiver] if classes[s]["service"] == service):
            for sm in classes[sub]["methods"]:
                if key(sm) == (name, tuple(params)) and "ACC_ABSTRACT" not in sm["flags"]:
                    found.append((sm["id"], "DECISIONS 25: implementation of an interface call"))
    return found


def is_super_constructor(method, call, c):
    """A constructor's call to its superclass's constructor: inheritance, which the extends
    edge already records (DECISIONS 38)."""
    return method["name"] == "<init>" and call[1] == "<init>" and call[0] == c["superclass"]


def load_calls(con, facts):
    """Add method-level calls edges, counted per (caller, callee) pair.

    A constructor call (new Owner()) is a call like any other (DECISIONS 38).
    """
    classes = analyzed(facts)
    below = implementers(classes)
    counts, provenance, dropped = Counter(), {}, Counter()
    for c in classes.values():
        for m in c["methods"]:
            for call in m["calls"]:
                if call[0] not in classes:
                    dropped["callee outside the analyzed classes"] += 1
                elif is_super_constructor(m, call, c):
                    dropped["superclass constructor"] += 1
                else:
                    for target, rule in targets(call, classes, below, c["service"]):
                        counts[m["id"], target] += 1
                        provenance[m["id"], target] = "bytecode" if rule == "declared" else rule
    con.executemany(EDGE, [(a, b, "calls", "method", "num_calls", n, provenance[a, b])
                           for (a, b), n in counts.items()])
    return dropped


def field_types(f):
    """The types a field names: List<Pet> names List and Pet."""
    return {f["type"].removesuffix("[]")} | set(f["signature_types"])


def load_types(con, facts):
    """Add uses (method -> entity), references (entity -> entity) and extends edges."""
    classes = analyzed(facts)
    others = {name: entities(classes) - {name} for name in classes}
    rows = []
    for name, c in classes.items():
        # uses: an entity named in a method's code, other than the method's own class.
        for m in c["methods"]:
            rows += [(m["id"], t, "uses", "method", "present", 1) for t in sorted(set(m["types"]) & others[name])]
        # references: an entity's fields whose type, generics included, names another entity.
        if has(c, {"Entity"}):
            fields = Counter(t for f in c["fields"] for t in field_types(f) & others[name])
            rows += [(name, t, "references", "class", "num_fields", n) for t, n in sorted(fields.items())]
        # extends: a direct superclass or interface that is itself a node.
        rows += [(name, s, "extends", "class", "present", 1) for s in sorted(t["name"] for t in supertypes(c, classes))]
    con.executemany(EDGE, [(*row, "bytecode") for row in rows])


def top_level_name(values):
    """The name= value of an annotation, not of one nested inside it (a @JoinColumn in a @JoinTable)."""
    depth = 0
    for line in values.splitlines():
        if depth == 0 and line.startswith('name="'):
            return line[len('name="'):-1]
        depth += line.count("(") - line.count(")")
    return None


def load_tables(con, facts):
    """Add a node for each table and a persists row from each entity to the tables it maps.

    @Table names the entity's table; a field's @JoinTable names a link table."""
    rows = []
    for name, c in analyzed(facts).items():
        if has(c, {"Entity"}):
            found = [a for a in c["annotations"] if simple(a) == "Table"]
            found += [a for f in c["fields"] for a in f["annotations"] if simple(a) == "JoinTable"]
            for table in sorted({top_level_name(a["values"]) for a in found} - {None}):
                rows.append((name, f"table:{table}"))

    # Tables belong to the shared schema, not to a service, so parent_service stays empty.
    for table_id in sorted({table_id for _, table_id in rows}):
        con.execute("INSERT INTO node (node_id, node_type, name) VALUES (?, 'table', ?)",
                    (table_id, table_id.removeprefix("table:")))
    con.executemany(EDGE, [(name, table, "persists", "class", "maps_table", 1, "bytecode") for name, table in rows])


def cascades(classes, entities):
    """For each entity, the entities a write to it cascades to directly."""
    return {name: set().union(*[field_types(f) & entities for f in c["fields"]
                               if any(CASCADE.search(a["values"]) for a in f["annotations"])])
            for name, c in classes.items() if name in entities}


def reached(entity, targets):
    """Every entity a write to 'entity' reaches through cascades, not counting itself."""
    return set(closure([entity], defaultdict(set, targets))) - {entity}


def repositories(classes, entities):
    """Each repository (an analyzed interface extending a Spring Data one) and the entity it serves."""
    found = {}
    for name, c in classes.items():
        if c["kind"] == "interface" and any(t.startswith(SPRING_DATA) for t in c["interfaces"]):
            served = set(c["signature_types"]) & entities      # JpaRepository<Owner, Integer>
            if len(served) == 1:
                found[name] = served.pop()
    return found


def load_persists(con, facts):
    """Add persist_read and persist_write rows from the repositories to the entities."""
    classes = analyzed(facts)
    domain = repositories(classes, entities(classes))
    rows = Counter()        # (source, entity, measure, provenance) -> number of methods or call sites

    # Methods declared in a repository read the entities they name.
    for repo in domain:
        for m in classes[repo]["methods"]:
            for t in sorted(set(m["types"]) & entities(classes)):
                rows[m["id"], t, "persist_read", "bytecode"] += 1

    # Calls to Spring Data's own methods (memo 5.3): the repository and the entity it serves.
    # A save... or delete... writes; anything else reads.
    for c in classes.values():
        for m in c["methods"]:
            for receiver, name, params, *_ in m["calls"]:
                if receiver in domain and declared(receiver, name, params, classes) is None:
                    measure = "persist_write" if WRITE_CALL.match(name) else "persist_read"
                    rows[receiver, domain[receiver], measure, "Spring Data call"] += 1

    # A write also writes every entity it cascades to (design: Database tables).
    targets = cascades(classes, entities(classes))
    for (src, entity, measure, _), n in list(rows.items()):
        if measure == "persist_write":
            for t in sorted(reached(entity, targets)):
                rows[src, t, "persist_write", "cascade closure"] += n

    con.executemany(EDGE, [(src, entity, "persists", "class" if src in classes else "method", measure, n, provenance)
                           for (src, entity, measure, provenance), n in rows.items()])


def closure(starts, follows):
    """Every node reachable from `starts`, with its fewest hops (the starts are 0)."""
    hops = {s: 0 for s in starts}
    queue = deque(starts)
    while queue:
        n = queue.popleft()
        for d in follows[n]:
            if d not in hops:
                hops[d] = hops[n] + 1
                queue.append(d)
    return hops


def load_endpoints(con, facts):
    """Add a node per endpoint and its endpoint_reach rows, the static closure from its entry methods.

    A node the request reaches only through a queue is marked background: it runs after the
    response, so its calls add load but not latency (DECISIONS 32, 59).
    """
    classes = analyzed(facts)
    node = {n: (node_type, parent_class, service) for n, node_type, parent_class, service in con.execute(
        "SELECT node_id, node_type, parent_class, parent_service FROM node")}

    # Handlers (one endpoint per HTTP method and path, DECISIONS 50) and the hooks Spring runs before them.
    endpoints, hooks = handlers(classes), defaultdict(list)
    for name, c in classes.items():
        hooks[name] = [m["id"] for m in c["methods"] if has(m, HOOKS)]

    # What a request needs (DECISIONS 11): the code it calls, the entities it reads or writes and
    # the entities JPA loads with them, every analyzed class its methods name, and the Spring
    # formatters for any type it reaches.
    follows, queued = defaultdict(set), set()
    for src, dst, measure in con.execute(
            "SELECT src_node, dst_node, measure FROM edge_fact "
            "WHERE edge_type IN ('calls', 'uses', 'persists', 'references') AND measure <> 'maps_table'"):
        follows[src].add(dst)
        if measure == "via_queue":
            queued.add((src, dst))
    for c in classes.values():
        for m in c["methods"]:
            follows[m["id"]] |= {t for t in m["types"] if t in node and node[t][0] in ("class", "entity")}
        # A call to an inherited method counts against the receiver (DECISIONS 3), but a
        # request still runs the inherited code, so the closure goes on into it.
        for method_id, m in inherited(c, classes).items():
            follows[method_id].add(m["id"])
        if FORMATTER in c["interfaces"]:
            for t in set(c["signature_types"]) & classes.keys():
                follows[t].add(c["name"])

    # The same, without crossing a queue: a message is not waited for (DECISIONS 33, 49).
    request_follows = defaultdict(set, {n: {d for d in ds if (n, d) not in queued} for n, ds in follows.items()})

    for http_method, path, handler in sorted(endpoints):
        _, controller, service = node[handler]
        endpoint_id = f"endpoint:{service.removeprefix('service:')}:{http_method} {path}"
        con.execute(
            "INSERT INTO node (node_id, node_type, name, parent_class, parent_service) "
            "VALUES (?, 'endpoint', ?, ?, ?)",
            (endpoint_id, f"{http_method} {path}", controller, service))
        starts = [handler] + hooks[controller]
        hops = closure(starts, follows)
        during = closure(starts, request_follows)      # what runs before the response
        by_class = {}
        for n, h in hops.items():
            c = node[n][1]
            by_class[c] = min(h, by_class.get(c, h))
        classes_during = {node[n][1] for n in during}
        rows = [(endpoint_id, n, "method", h, int(n not in during)) for n, h in hops.items() if node[n][0] == "method"]
        rows += [(endpoint_id, c, "class", h, int(c not in classes_during)) for c, h in by_class.items()]
        con.executemany(
            "INSERT INTO endpoint_reach (endpoint, node_id, unit_level, hops, background) VALUES (?, ?, ?, ?, ?)",
            rows)


def load_stateless(con, facts):
    """Mark the stateless classes (DECISIONS 60): concrete classes that read or write no table,
    send or receive no message, make no HTTP call and call no analyzed class but data objects,
    shared classes and each other, such as DTOs, assemblers, parsers and validators. Like data
    objects, a split ships them in every service, so a call to one never crosses the network.
    Run after the calls, queues, HTTP calls and persists are loaded."""
    classes = analyzed(facts)
    parent = dict(con.execute("SELECT node_id, parent_class FROM node WHERE node_type = 'method'"))
    local = {n for n, in con.execute("SELECT target_id FROM annotation WHERE kind IN ('data_object', 'shared')")}
    local |= {n for n, in con.execute("SELECT node_id FROM node WHERE node_type = 'entity'")}
    controllers = {c for c, in con.execute("SELECT DISTINCT parent_class FROM node WHERE node_type = 'endpoint'")}
    candidates = {n for n, c in classes.items()
                  if c["kind"] == "class" and n not in local | controllers
                  and not any("ACC_ABSTRACT" in m["flags"] for m in c["methods"])}
    calls = defaultdict(set)        # class -> the other analyzed classes it calls
    for src, dst, edge_type, measure in con.execute("SELECT src_node, dst_node, edge_type, measure FROM edge_fact"):
        owner = parent.get(src, src)
        if edge_type in ("persists", "publishes", "subscribes") or measure in ("via_queue", "via_http"):
            candidates.discard(owner)
            if edge_type == "subscribes" or measure == "via_queue":
                candidates.discard(parent.get(dst, dst))
        elif edge_type == "calls":
            callee = parent.get(dst, dst)
            constructor = dst.partition("::")[2].split("(")[0] == callee      # stays local (DECISIONS 45)
            if callee != owner and callee in classes and callee not in local and not constructor:
                calls[owner].add(callee)
    stateless = set(candidates)
    while drop := {c for c in stateless if calls[c] - stateless}:
        stateless -= drop
    con.executemany("INSERT INTO annotation (target_type, target_id, kind, label, rationale, source) "
                    "VALUES ('node', ?, 'stateless', 'stateless class', 'DECISIONS 60', 'computed')",
                    [(n,) for n in sorted(stateless)])
    return stateless


def main(facts_path, db_path, markers_path=None):
    db_path = Path(db_path)
    if db_path.exists():
        db_path.unlink()    # always rebuild from the facts, never add to an old file

    facts = read_facts(facts_path)
    con = connect(db_path)
    with con:
        load_nodes(con, facts, read_markers(markers_path))
        dropped = load_calls(con, facts)
        not_placed = load_messaging(con, facts)       # queues (DECISIONS 49), before the endpoints' reach
        not_placed += load_http(con, facts, analyzed(facts))   # calls between services (DECISIONS 51)
        load_types(con, facts)
        load_tables(con, facts)
        load_persists(con, facts)
        load_endpoints(con, facts)
        load_stateless(con, facts)      # after the calls, queues, HTTP calls and persists

    print(f"Loaded {facts_path} into {db_path}")

    for node_type, n in con.execute(
            "SELECT node_type, COUNT(*) FROM node GROUP BY node_type ORDER BY node_type"):
        print(f"    {node_type:8} {n}")

    for edge_type, provenance, rows, total in con.execute(
            "SELECT edge_type, provenance, COUNT(*), SUM(value) FROM edge_fact "
            "GROUP BY edge_type, provenance ORDER BY edge_type, provenance"):
        print(f"    {edge_type} ({provenance}): {rows} rows, value total {total:.0f}")

    for unit_level, rows in con.execute(
            "SELECT unit_level, COUNT(*) FROM endpoint_reach GROUP BY unit_level ORDER BY unit_level"):
        print(f"    endpoint_reach ({unit_level}): {rows} rows")

    for reason, n in sorted(dropped.items()):
        print(f"    dropped, {reason}: {n}")

    for reason, n in sorted(not_placed.items()):
        print(f"    not placed, {reason}: {n}")

    for name, services in con.execute(
            "SELECT target_id, label FROM annotation WHERE kind = 'shared' ORDER BY target_id"):
        print(f"    shared, {name}: in {services}")

    stateless = [n for n, in con.execute("SELECT target_id FROM annotation WHERE kind = 'stateless' ORDER BY target_id")]
    print(f"    stateless classes: {len(stateless)} ({', '.join(n.rsplit('.', 1)[-1] for n in stateless)})")

    for kind, n in con.execute(
            "SELECT label, COUNT(*) FROM annotation WHERE kind = 'data_object' GROUP BY label ORDER BY label"):
        print(f"    data objects, {kind}: {n}")

    con.close()


if __name__ == "__main__":
    main(*sys.argv[1:4])
