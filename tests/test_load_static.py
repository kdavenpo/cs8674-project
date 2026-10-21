from pathlib import Path

import pytest 

from loader.db import connect 
from loader.load_static import EXCLUDED, load_nodes 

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
    