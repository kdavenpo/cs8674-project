import sqlite3
from pathlib import Path

import pytest

SCHEMA = Path(__file__).resolve().parent.parent / "db" / "schema.sql"

EXPECTED_TABLES = {
    "node", "edge_fact", "endpoint_reach", "endpoint_load", "endpoint_call", "decomposition",
    "decomp_parent", "cluster", "assignment", "metric_result", "annotation",
}

@pytest.fixture
def db():
    con = sqlite3.connect(":memory:")
    con.executescript(SCHEMA.read_text(encoding="utf-8"))
    con.execute("INSERT INTO node (node_id, node_type, name) VALUES ('A', 'class', 'A'), ('B', 'class', 'B')")
    yield con
    con.close()

def add_edge(db, src="A", dst="B", signal="static"):
    db.execute(
        "INSERT INTO edge_fact (src_node, dst_node, edge_type, signal, unit_level, measure, value) "
        "VALUES (?, ?, 'calls', ?, 'class', 'num_calls', 1)",
        (src, dst, signal),
    )

def test_all_tables_created(db):
    names = {row[0] for row in db.execute("SELECT name FROM sqlite_master WHERE TYPE = 'table'")}
    assert names == EXPECTED_TABLES 

def test_good_edge_accepted(db):
    add_edge(db)

def test_misspelled_signal_rejected(db):
    with pytest.raises(sqlite3.IntegrityError):
        add_edge(db, signal="runtime")

def test_unknown_node_rejected(db):
    with pytest.raises(sqlite3.IntegrityError):
        add_edge(db, dst="C")

def test_duplicate_edge_rejected(db):
    add_edge(db)
    with pytest.raises(sqlite3.IntegrityError):
        add_edge(db)
