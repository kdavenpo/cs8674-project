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

def main(snapshot, db_path):
    db_path = Path(db_path)
    if db_path.exists():
        db_path.unlink()    # always rebuild from the snapshot, never add to an old file 
    
    con = connect(db_path)
    with con:
        load_nodes(con, snapshot)
        dropped = load_calls(con, snapshot)

    print(f"Loaded {snapshot} into {db_path}")
    
    for node_type, n in con.execute(
            "SELECT node_type, COUNT(*) FROM node GROUP BY node_type ORDER BY node_type"):
        print(f"    {node_type:8} {n}")

    for edge_type, provenance, rows, calls in con.execute(
            "SELECT edge_type, provenance, COUNT(*), SUM(value) FROM edge_fact "
            "GROUP BY edge_type, provenance ORDER BY edge_type, provenance"):
        print(f"    {edge_type} ({provenance}): {rows} pairs, {calls:.0f} call sites")
    for reason, n in sorted(dropped.items()):
        print(f"    dropped, {reason}: {n}")
    
    con.close()

if __name__ == "__main__":
    main(sys.argv[1], sys.argv[2])
