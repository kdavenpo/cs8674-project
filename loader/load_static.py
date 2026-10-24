"""
Load the static snapshot (Sellami's analyzer output) into the project database.

The rules applied here are fixed in the freeze memo of 2026-10-18, section 5. 

Use from the repo root: 
    python -m loader.load_static data/static/2026-10-18 data/project.db

"""
import json
import re
import sys
from collections import Counter
from pathlib import Path, PureWindowsPath 

from loader.db import connect 

# Memo 5.2: application, configuration and native-hint classes are not nodes. 
EXCLUDED = {
    "PetClinicApplication", "PetClinicRuntimeHints", "CacheConfiguration", 
    "WebConfiguration", "VetsServiceApplication", "CacheConfig",
}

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

def read_json(snapshot, file_name, key):
    with open(Path(snapshot) / "analysis" / file_name, encoding="utf-8") as f:
        return json.load(f)[key]


def source_path(file_path):
    """
    Split an analyzer path into (service, path from the service folder).

    The analyzer ran on Windows over subject-src\\clinic-core and subject-src\\vets,
    so the folder after subject-src names the service.
    """
    parts = PureWindowsPath(file_path).parts 
    i = parts.index("subject-src")
    return parts[i + 1], "/".join(parts[i + 1:])

def load_nodes(con, snapshot): 
    """
    Add service, class and method nodes
    """
    classes = [c for c in read_json(snapshot, "typeData.json", "classes")
               if c["simpleName"] not in EXCLUDED]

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

def load_calls(con, snapshot):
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

    # Unresolved calls (invocationData.json). Credit inherited Spring Data calls to the one domain 
    # repository the calling class holds as a field; drop the rest. 
    repositories = {c["fullName"] for c in classes
                    if any(t.startswith("org.springframework.data.") for t in c["inheritedTypes"])}
    held = {c["fullName"]: [f for f in c["fieldTypes"] if f in repositories] for c in classes}
    for inv in read_json(snapshot, "invocationData.json", "invocations"):
        caller = f'{inv["invokingObject"]}::{inv["invokingMethod"]}'
        repos = held.get(inv["invokingObject"], [])
        if caller in nodes and SPRING_DATA_CALL.match(inv["invokedMethod"]) and len(repos) == 1:
            counts[caller, repos[0]] += 1
            provenance[caller, repos[0]] = "memo 5.3: inherited Spring Data call"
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

def main(snapshot, db_path):
    db_path = Path(db_path)
    if db_path.exists():
        db_path.unlink()    # always rebuild from the snapshot, never add to an old file 
    
    con = connect(db_path)
    with con:
        load_nodes(con, snapshot)
        dropped = load_calls(con, snapshot)
        load_types(con, snapshot)
        load_tables(con, snapshot)

    print(f"Loaded {snapshot} into {db_path}")
    
    for node_type, n in con.execute(
            "SELECT node_type, COUNT(*) FROM node GROUP BY node_type ORDER BY node_type"):
        print(f"    {node_type:8} {n}")

    for edge_type, provenance, rows, total in con.execute(
            "SELECT edge_type, provenance, COUNT(*), SUM(value) FROM edge_fact "
            "GROUP BY edge_type, provenance ORDER BY edge_type, provenance"):
        print(f"    {edge_type} ({provenance}): {rows} rows, value total {total:.0f}")
    for reason, n in sorted(dropped.items()):
        print(f"    dropped, {reason}: {n}")
    
    con.close()

if __name__ == "__main__":
    main(sys.argv[1], sys.argv[2])
