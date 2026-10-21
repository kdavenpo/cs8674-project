from pathlib import Path

import pytest 

from loader.db import connect 
from loader.load_static import EXCLUDED, load_calls, load_nodes 

SNAPSHOT = Path(__file__).resolve().parent.parent / "data" / "static" / "2026-10-18"

@pytest.fixture
def db():
    con = connect(":memory:")
    load_nodes(con, SNAPSHOT)
    yield con 
    con.close() 

def count(db, node_type):
    return db.execute("SELECT COUNT(*) FROM node WHERE node_type = ?", (node_type,)).fetchone()[0]

def test_node_counts(db):
    assert count(db, "service") == 2
    assert count(db, "class") + count(db, "entity") == 20   #26 analyzed minus 6 excluded
    assert count(db, "entity") == 7
    assert count(db, "method") == 127

def test_excluded_classes_are_not_nodes(db):
    names = {row[0] for row in db.execute("SELECT name FROM node")}
    assert not names & EXCLUDED 

def test_each_service_has_its_own_vet_entity(db):
    rows = db.execute(
        "SELECT parent_service FROM node WHERE name = 'Vet' AND node_type = 'entity' ORDER BY 1"
    ).fetchall()
    assert rows == [("service:clinic-core",), ("service:vets",)]

@pytest.fixture
def calls_db(db):
    load_calls(db, SNAPSHOT)   
    return db 

def short(name):
    return name.removeprefix("org.springframework.samples.petclinic.")

def test_call_counts(calls_db):
    rows = {provenance: (n, total) for provenance, n, total in calls_db.execute(
        "SELECT provenance, COUNT(*), SUM(value) FROM edge_fact WHERE edge_type = 'calls' GROUP BY provenance")} 
    assert rows["analyzer"] == (71, 78)
    assert rows["memo 5.3: inherited Spring Data call"] == (6, 6)

def test_inherited_calls_go_to_the_held_repository(calls_db):
    pairs = {(short(caller), short(repo)) for caller, repo in calls_db.execute(
        "SELECT n.parent_class, e.dst_node FROM edge_fact e JOIN node n ON n.node_id = e.src_node "
        "WHERE e.provenance LIKE 'memo 5.3%'")}
    assert pairs == {
        ("owner.OwnerController", "owner.OwnerRepository"),
        ("owner.PetController", "owner.OwnerRepository"),
        ("owner.VisitController", "owner.OwnerRepository"),
        ("vets.web.VetResource", "vets.model.VetRepository"),
    }

def test_no_call_crosses_services(calls_db):
    crossing = calls_db.execute(
        "SELECT COUNT(*) FROM edge_fact e "
        "JOIN node s ON s.node_id = e.src_node JOIN node d ON d.node_id = e.dst_node "
        "WHERE e.edge_type = 'calls' AND s.parent_service <> d.parent_service").fetchone()[0]
    assert crossing == 0
    
