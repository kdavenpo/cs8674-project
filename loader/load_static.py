"""
Load the static snapshot (Sellami's analyzer output) into the project database.

The rules applied here are fixed in the freeze memo of 2026-10-18, section 5 and its addenda.
The second argument is the javap output of the same frozen code (step 3a), used to find receivers.

Use from the repo root:
    python -m loader.load_static data/static/2026-10-18 data/bytecode/2026-10-25 data/project.db

"""
import json
import re
import sys
from collections import Counter, defaultdict, deque
from pathlib import Path, PurePosixPath, PureWindowsPath 

from loader.db import connect 

# Constants 

# Memo 5.2: application, configuration and native-hint classes are not nodes. Stated as a rule,
# so it carries to other Spring systems; on PetClinic it picks out the six classes the memo names.
INFRASTRUCTURE = re.compile(r"^@(?:[\w.]+\.)?(?:SpringBootApplication|Configuration)\b", re.MULTILINE)
NATIVE_HINTS = "org.springframework.aot.hint.RuntimeHintsRegistrar"

# A class annotated @Entity maps a table, so it is an entity node. Match the simple
# name: in vets the analyzer could not resolve jakarta.persistence and wrote 
# @org.springframework.samples.petclinic.vets.model.Entity instead. 
ENTITY = re.compile(r"@(?:[\w.]+\.)?Entity\b")

# Memo 5.3: Spring Data generates these methods, so the analyzer cannot resolve them. 
SPRING_DATA_CALL = re.compile(r"(save|findAll|findById|delete\w*)\(")

# A field declaration in the analyzer's printed source: four-space indent, modifiers,
# then the type and the name. Methods never match, because a "(" follows their name.
FIELD = re.compile(
    r"^    (?:(?:private|protected|public|static|final|transient)\s+)+([^=;(]+?)\s+\w+\s*[=;]",
    re.MULTILINE)
TYPE_NAME = re.compile(r"[\w.]+")

# @Table and @JoinTable name the tables an entity maps. Short annotation name, as for 
# @Entity (DECISIONS 7): the analyzer left the vets annotations unresolved. 
TABLE = re.compile(r'@(?:[\w.]+\.)?(?:Table|JoinTable)\(name = "(\w+)"')

# Spring Data method names that write; every other repository method reads
WRITE_CALL = re.compile(r"(save|delete)\w*\(")

# Cascade types that carry a write on to the associated entity (design: Database tables)
CASCADE = re.compile(r"CascadeType\.(?:ALL|PERSIST|MERGE)\b")

# The entity a repository serves: JpaRepository<Owner, Integer>.
DOMAIN_TYPE = re.compile(r"Repository<([\w.]+),")

# Spring MVC request mappings. A method's paths are appended to its class's @RequestMapping path. 
MAPPING = re.compile(r"^@(?:[\w.]+\.)?(Get|Post|Put|Delete|Patch|Request)Mapping\b(?:\((.*)\))?", re.MULTILINE)
PATH = re.compile(r'"(/[^"]*)"')

# Methods Spring runs before every handler in the same controller. 
HOOK = re.compile(r"^@(?:[\w.]+\.)?(?:ModelAttribute|InitBinder)\b", re.MULTILINE)

# A Spring formatter and the type it converts: implements Formatter<PetType>
FORMATTER = re.compile(r"implements\s[^{]*\bFormatter<([\w.]+)>")

# javap -c -p output (step 3a): class headers, method headers, and the comment on each call.
# javap leaves out the receiver's class when it is the class being printed.
JAVAP_CLASS = re.compile(r"^(?:[\w ]+ )?(?:class|interface) ([\w.$]+)")
JAVAP_METHOD = re.compile(r"^  (?:[\w$.\[\]]+ )*?([\w$.]+)\((.*)\)(?: throws [\w$., ]+)?;$")
JAVAP_CALL = re.compile(r"// (?:Interface)?Method (?:([\w/$]+)\.)?([\w$]+):\(([^)]*)\)")
GENERIC = re.compile(r"<[^<>]*>")
DESCRIPTOR = re.compile(r"(\[*)(?:L([\w/$]+);|([BCDFIJSZ]))")
PRIMITIVE = {"B": "byte", "C": "char", "D": "double", "F": "float",
             "I": "int", "J": "long", "S": "short", "Z": "boolean"}

def read_json(snapshot, file_name, key):
    with open(Path(snapshot) / "analysis" / file_name, encoding="utf-8") as f:
        return json.load(f)[key]

def source_path(file_path):
    """Split an analyzer path into (service, path from the service folder).

    Each service is a Maven or Gradle module, so its folder is the one that holds src/main.
    Accepts Windows or POSIX paths.
    """
    path = PureWindowsPath(file_path) if "\\" in file_path else PurePosixPath(file_path)
    parts = path.parts
    i = next(i for i in range(1, len(parts) - 1) if parts[i] == "src" and parts[i + 1] == "main")
    return parts[i - 1], "/".join(parts[i - 1:])

def is_infrastructure(c):
    """True for an application, configuration or native-hint class (memo 5.2)."""
    return bool(INFRASTRUCTURE.search(annotations(c["content"]))) or NATIVE_HINTS in c["inheritedTypes"]

def load_nodes(con, snapshot): 
    """
    Add service, class and method nodes
    """
    classes = [c for c in read_json(snapshot, "typeData.json", "classes")
               if not is_infrastructure(c)]

    service_of = {}
    for c in classes: 
        service, path = source_path(c["filePath"])
        service_of[c["fullName"]] = f"service:{service}"

    for service_id in sorted(set(service_of.values())):
        con.execute(
            "INSERT INTO node (node_id, node_type, name) VALUES (?, 'service', ?)",
            (service_id, service_id.removeprefix("service:")),
        )

    # A class is its own parent_class, so rolling methods up to classes is a GROUP BY
    for c in classes: 
        service, path = source_path(c["filePath"])
        node_type = "entity" if ENTITY.search(c["content"]) else "class"
        con.execute(
            "INSERT INTO node (node_id, node_type, name, fqn, parent_class, parent_service, file_path) "
            "VALUES (?, ?, ?, ?, ?, ?, ?)",
            (c["fullName"], node_type, c["simpleName"], c["fullName"], c["fullName"], service_of[c["fullName"]], path),
        )

    # Memo 5.4: only methods written in an analyzed class. isLocal is false for inherited ones such as Object.getClass().
    for m in read_json(snapshot, "methodData.json", "methods"):
        parent = m["parentName"]
        if m["isLocal"] and parent in service_of:
            con.execute(
                "INSERT INTO node (node_id, node_type, name, fqn, parent_class, parent_service) "
                "VALUES (?, 'method', ?, ?, ?, ?)",
                (m["fullName"], m["simpleName"], m["fullName"], parent, service_of[parent]),
            )

def erase(text):
    """Drop generic arguments, as the analyzer's method names do: List<Pet> becomes List."""
    while GENERIC.search(text):
        text = GENERIC.sub("", text)
    return text

def descriptor_types(descriptor):
    """JVM parameter descriptor to Java type names: ILjava/lang/String; -> (int, java.lang.String)."""
    return tuple((name.replace("/", ".") if name else PRIMITIVE[primitive]) + "[]" * len(dims)
                 for dims, name, primitive in DESCRIPTOR.findall(descriptor))

def compiled_calls(bytecode):
    """Each compiled method's calls, from the javap output: method -> Counter of
    (receiver class, method name, parameter types). javac records the receiver's class."""
    calls = defaultdict(Counter)
    for path in sorted(Path(bytecode).glob("*.javap.txt")):
        cls = method = None
        for line in path.read_text(encoding="utf-8-sig").splitlines():
            header = JAVAP_CLASS.match(line)
            signature = JAVAP_METHOD.match(erase(line))
            call = JAVAP_CALL.search(line)
            if header:
                cls, method = header.group(1), None
            elif signature and cls:
                name, params = signature.groups()
                method = f"{cls}::{name}({params.replace(', ', ',')})"
            elif call and method:
                receiver, name, descriptor = call.groups()
                receiver = receiver.replace("/", ".") if receiver else cls
                calls[method][receiver, name, descriptor_types(descriptor)] += 1
    return calls

def subclasses(classes, nodes):
    """Each analyzed class mapped to the analyzed classes below it in the hierarchy."""
    parents = {c["fullName"]: [t for t in c["inheritedTypes"] if t in nodes]
               for c in classes if c["fullName"] in nodes}
    below = defaultdict(set)
    for c in parents:
        todo = list(parents[c])
        while todo:
            p = todo.pop()
            below[p].add(c)
            todo.extend(parents.get(p, []))
    return below

def held_repositories(classes):
    """
    Each class's domain repository field, when it holds exactly one (memo 5.3).
    
    A domain repository is an analyzed interface that extends a Spring Data type. 
    """
    repositories = {c["fullName"] for c in classes
                    if any(t.startswith("org.springframework.data.") for t in c["inheritedTypes"])}
    held = {}
    for c in classes:
        repos = [f for f in c["fieldTypes"] if f in repositories]
        if len(repos) == 1:
            held[c["fullName"]] = repos[0]
    return held 


def load_calls(con, snapshot, bytecode=None):
    """Add method-level calls edges, counted per (caller, callee) pair."""
    classes = read_json(snapshot, "typeData.json", "classes")
    nodes = {row[0] for row in con.execute("SELECT node_id FROM node")}

    counts = Counter()      # (caller, callee)  -> number of call sites
    provenance = {}
    dropped = Counter()

    # Resolved calls, from each method's two invocation lists 
    for m in read_json(snapshot, "methodData.json", "methods"):
        for inv in m["localInvocations"] + m["invocations"]:
            caller = f'{inv["invokingObject"]}::{inv["invokingMethod"]}'
            callee = f'{inv["invokedObject"]}::{inv["invokedMethod"]}'
            if caller not in nodes:
                dropped["caller is not a node"] += 1
            elif callee in nodes: 
                counts[caller, callee] += 1
                provenance[caller, callee] = "analyzer"
            elif inv["invokedObject"] in nodes:
                dropped["callee has no method node"] += 1   # e.g. an implicit constructor
            else:
                dropped["callee outside the analyzed classes"] += 1

    # Memo 9 (DECISIONS 3): a call to a method declared in a superclass counts against the
    # receiver's class, read from the compiled classes.
    if bytecode:
        compiled = compiled_calls(bytecode)
        below = subclasses(classes, nodes)
        for (caller, callee), n in list(counts.items()):
            declaring, method = callee.split("::", 1)
            name, params = method[:-1].split("(")
            types = tuple(params.split(",")) if params else ()
            found = {r: k for (r, called, t), k in compiled[caller].items()
                     if called == name and t == types and r in below[declaring]}
            if found:
                del counts[caller, callee]
                for receiver, k in found.items():
                    target = f"{receiver}::{method}" if f"{receiver}::{method}" in nodes else receiver
                    counts[caller, target] += k
                    provenance[caller, target] = "memo 9: receiver from bytecode"

    # Unresolved calls (invocationData.json). Credit inherited Spring Data calls to the one domain 
    # repository the calling class holds as a field; drop the rest. 
    held = held_repositories(classes)
    for inv in read_json(snapshot, "invocationData.json", "invocations"):
        caller = f'{inv["invokingObject"]}::{inv["invokingMethod"]}'
        repo = held.get(inv["invokingObject"])
        if caller in nodes and SPRING_DATA_CALL.match(inv["invokedMethod"]) and repo:
            counts[caller, repo] += 1
            provenance[caller, repo] = "memo 5.3: inherited Spring Data call"
        else:
            dropped["unresolved"] += 1

    # The callee of a credited call is the repository class: its inherited methods have no node. 
    for (caller, callee), n in counts.items():
        con.execute(
            "INSERT INTO edge_fact (src_node, dst_node, edge_type, signal, unit_level, measure, value, provenance) "
            "VALUES (?, ?, 'calls', 'static', 'method', 'num_calls', ?, ?)",
            (caller, callee, n, provenance[caller, callee]),
        )
    return dropped 

def load_types(con, snapshot):
    """Add uses (method -> entity), references (entity -> entity) and extends edges."""
    node_type = dict(con.execute("SELECT node_id, node_type FROM node"))
    entities = {n for n, t in node_type.items() if t == "entity"}
    rows = []

    # uses: an entity named in a method's code, other than the method's own class.
    for m in read_json(snapshot, "methodData.json", "methods"):
        if m["fullName"] in node_type:
            used = set(m["referencedTypes"]) & (entities - {m["parentName"]})
            for t in sorted(used):
                rows.append((m["fullName"], t, "uses", "method", "present", 1))

    for c in read_json(snapshot, "typeData.json", "classes"):
        name = c["fullName"]
        if name not in node_type:
            continue

        # references: an entity's fields whose type names another entity. Read from the
        # source text, because fieldTypes drops generics (List<Pet> is just java.util.List).
        if name in entities:
            fields = Counter()
            for field_type in FIELD.findall(c["content"]):
                for t in set(TYPE_NAME.findall(field_type)) & (entities - {name}):
                    fields[t] += 1
            for t, n in sorted(fields.items()):
                rows.append((name, t, "references", "class", "num_fields", n))

        # extends: a superclass or interface that is itself a node.
        for t in sorted(set(c["inheritedTypes"]) & node_type.keys()):
            rows.append((name, t, "extends", "class", "present", 1))

    con.executemany(
        "INSERT INTO edge_fact (src_node, dst_node, edge_type, signal, unit_level, measure, value, provenance) "
        "VALUES (?, ?, ?, 'static', ?, ?, ?, 'analyzer')",
        rows,
    )

def load_tables(con, snapshot):
    """Add a node for each table and a persists row from each entity to the tables it maps."""
    entities = {row[0] for row in con.execute("SELECT node_id FROM node WHERE node_type = 'entity'")}
    rows = []
    for c in read_json(snapshot, "typeData.json", "classes"):
        if c["fullName"] in entities: 
            for table in sorted(set(TABLE.findall(c["content"]))):
                rows.append((c["fullName"], f"table:{table}"))

    # Tables belong to the shared schema, not to a service, so parent_service stays empty. 
    for table_id in sorted({table_id for _, table_id in rows}):
        con.execute(
            "INSERT INTO node (node_id, node_type, name) VALUES (?, 'table', ?)",
            (table_id, table_id.removeprefix("table:")),
        )
    con.executemany(
        "INSERT INTO edge_fact (src_node, dst_node, edge_type, signal, unit_level, measure, value, provenance) "
        "VALUES (?, ?, 'persists', 'static', 'class', 'maps_table', 1, 'analyzer')",
        rows,
    )

def cascades(classes, entities):
    """
    For each entity, the entities a write to it cascades to directly.
    The analyzer prints each annotation on its own line above the field it annotates.
    """
    targets = {}
    for c in classes:
        if c["fullName"] not in entities:
            continue
        found, annotations = set(), ""
        for line in c["content"].splitlines():
            if line.strip().startswith("@"):
                annotations += line
                continue
            field = FIELD.match(line)
            if field and CASCADE.search(annotations):
                found |= set(TYPE_NAME.findall(field.group(1))) & entities
            annotations = ""
        targets[c["fullName"]] = found
    return targets

def reached(entity, targets):
    """Every entity a write to 'entity' reaches through cascades, not counting itself."""
    seen, todo = set(), [entity]
    while todo:
        for t in targets.get(todo.pop(), ()):
            if t not in seen:
                seen.add(t)
                todo.append(t)
    return seen - {entity}

def load_persists(con, snapshot):
    """Add persist_read and persist_write rows from the repositories to the entities."""
    classes = read_json(snapshot, "typeData.json", "classes")
    node_type = dict(con.execute("SELECT node_id, node_type FROM node"))
    entities = {n for n, t in node_type.items() if t == "entity"}
    domain = {c["fullName"]: DOMAIN_TYPE.search(c["content"]).group(1)
              for c in classes if c["fullName"] in node_type and DOMAIN_TYPE.search(c["content"])}
    rows = Counter()        # (source, entity, measure, provenance) -> number of methods or call sites 

    # Methods declared in a repository: the entities named in the method. 
    for m in read_json(snapshot, "methodData.json", "methods"):
        if m["parentName"] in domain and m["fullName"] in node_type:
            measure = "persist_write" if WRITE_CALL.match(m["simpleName"] + "(") else "persist_read"
            for t in sorted(set(m["referencedTypes"]) & entities):
                rows[m["fullName"], t, measure, "analyzer"] += 1

    # Inherited Spring Data calls (memo 5.3): the repository class and the entity it serves 
    held = held_repositories(classes)
    for inv in read_json(snapshot, "invocationData.json", "invocations"):
        repo = held.get(inv["invokingObject"])
        caller = f'{inv["invokingObject"]}::{inv["invokingMethod"]}'
        if caller in node_type and SPRING_DATA_CALL.match(inv["invokedMethod"]) and repo:
            measure = "persist_write" if WRITE_CALL.match(inv["invokedMethod"]) else "persist_read"
            rows[repo, domain[repo], measure, "memo 5.3: inherited Spring Data call"] +=1

    # A write also writes every entity it cascades to (design: Database tables)
    targets = cascades(classes, entities)
    for (src, entity, measure, _), n in list(rows.items()):
        if measure == "persist_write":
            for t in sorted(reached(entity, targets)):
                rows[src, t, "persist_write", "cascade closure"] +=n

    for (src, entity, measure, provenance), n in rows.items():
        unit_level = "method" if node_type[src] == "method" else "class"
        con.execute(
            "INSERT INTO edge_fact (src_node, dst_node, edge_type, signal, unit_level, measure, value, provenance) "
            "VALUES (?, ?, 'persists', 'static', ?, ?, ?, ?)",
            (src, entity, unit_level, measure, n, provenance)
        )

def annotations(content):
    """The annotation lines above a class or method declaration, skipping its Javadoc."""
    lines = []
    for line in content.splitlines():
        stripped = line.strip()
        if stripped.startswith("@"):
            lines.append(stripped)
        elif stripped and not stripped.startswith(("/", "*")):
            break
    return "\n".join(lines)

def paths(arguments):
    """The paths in a mapping annotation's arguments; no path means the empty path."""
    return PATH.findall(arguments or "") or [""]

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

def load_endpoints(con, snapshot):
    """Add a node per endpoint and its endpoint_reach rows, the static closure from its entry methods."""
    node = {n: (node_type, parent_class, service) for n, node_type, parent_class, service in con.execute(
        "SELECT node_id, node_type, parent_class, parent_service FROM node")}

    # Class-level @RequestMapping path, if any.
    prefix = {}
    for c in read_json(snapshot, "typeData.json", "classes"):
        if c["fullName"] in node:
            found = [a for a in MAPPING.finditer(annotations(c["content"])) if a.group(1) == "Request"]
            prefix[c["fullName"]] = paths(found[0].group(2))[0] if found else ""

    # Handlers (one endpoint per HTTP method and path) and the hooks Spring runs before them. 
    endpoints = []
    hooks = defaultdict(list)
    for m in read_json(snapshot, "methodData.json", "methods"):
        if m["fullName"] not in node:
            continue
        method_annotations = annotations(m["content"])
        if HOOK.search(method_annotations):
            hooks[m["parentName"]].append(m["fullName"])
        for a in MAPPING.finditer(method_annotations):
            if a.group(1) != "Request":   # a method-level @RequestMapping names no HTTP method
                for path in paths(a.group(2)):
                    endpoints.append((a.group(1).upper(), (prefix[m["parentName"]] + path) or "/", m["fullName"]))

    # What a request needs (DECISIONS 11): the code it calls, the entities it reads or writes and
    # the entities JPA loads with them, every analyzed class its methods name, and the Spring
    # formatters for any type it reaches.
    follows = defaultdict(set)
    for src, dst in con.execute(
            "SELECT src_node, dst_node FROM edge_fact "
            "WHERE edge_type IN ('calls', 'uses', 'persists', 'references') AND measure <> 'maps_table'"):
        follows[src].add(dst)   
    for m in read_json(snapshot, "methodData.json", "methods"):
        if m["fullName"] in node:
            follows[m["fullName"]] |= {t for t in m["referencedTypes"]
                                       if t in node and node[t][0] in ("class", "entity")}
    for c in read_json(snapshot, "typeData.json", "classes"):
        target = FORMATTER.search(c["content"])
        if c["fullName"] in node and target and target.group(1) in node:
            follows[target.group(1)].add(c["fullName"])

    for http_method, path, handler in sorted(endpoints):
        _, controller, service = node[handler]
        endpoint_id = f"endpoint:{service.removeprefix('service:')}:{http_method} {path}"
        con.execute(
            "INSERT INTO node (node_id, node_type, name, parent_class, parent_service) "
            "VALUES (?, 'endpoint', ?, ?, ?)",
            (endpoint_id, f"{http_method} {path}", controller, service),
        )
        hops = closure([handler] + hooks[controller], follows)
        by_class = {}
        for n, h in hops.items():
            c = node[n][1]
            by_class[c] = min(h, by_class.get(c, h))
        rows = [(endpoint_id, n, "method", h) for n, h in hops.items() if node[n][0] == "method"]
        rows += [(endpoint_id, c, "class", h) for c, h in by_class.items()]
        con.executemany(
            "INSERT INTO endpoint_reach (endpoint, node_id, unit_level, hops) VALUES (?, ?, ?, ?)",
            rows,
        )

def main(snapshot, bytecode, db_path):
    db_path = Path(db_path)
    if db_path.exists():
        db_path.unlink()    # always rebuild from the snapshot, never add to an old file 
    
    con = connect(db_path)
    with con:
        load_nodes(con, snapshot)
        dropped = load_calls(con, snapshot, bytecode)
        load_types(con, snapshot)
        load_tables(con, snapshot)
        load_persists(con, snapshot)
        load_endpoints(con, snapshot)

    print(f"Loaded {snapshot} into {db_path}")
    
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
    
    con.close()

if __name__ == "__main__":
    main(sys.argv[1], sys.argv[2], sys.argv[3])
