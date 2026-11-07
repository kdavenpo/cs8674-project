from pathlib import Path

import pytest

from loader.db import connect
from loader.load_dynamic import check_mappings, load_run, path_matcher
from loader.load_static import (
    load_calls, load_endpoints, load_nodes, load_persists, load_tables, load_types, read_facts,
)

DATA = Path(__file__).resolve().parent.parent / "data"
FACTS = read_facts(DATA / "static" / "2026-11-07" / "facts.json")
RUN = DATA / "dynamic" / "2026-10-25-run1"

@pytest.fixture
def db():
    con = connect(":memory:")
    load_nodes(con, FACTS)
    load_calls(con, FACTS)
    for load in (load_types, load_tables, load_persists, load_endpoints):
        load(con, FACTS)
    load_run(con, RUN)
    yield con
    con.close()

def requests(db):
    """Endpoint name -> (requests, error responses) for the run."""
    return {name: (n, failures) for name, n, failures in db.execute(
        "SELECT e.name, l.num_requests, l.failures FROM endpoint_load l "
        "JOIN node e ON e.node_id = l.endpoint WHERE l.run_id = ?", (RUN.name,))}

def test_counts_match_locust(db):
    counted = requests(db)
    assert len(counted) == 16                                      # every endpoint exercised
    assert sum(n for n, _ in counted.values()) == 2936             # Locust's total for the run
    assert counted["GET /owners/{ownerId}"] == (575, 0)
    assert counted["GET /vets"] == (298, 0)

def test_error_page_requests_count_for_their_endpoint(db):
    assert requests(db)["GET /oups"] == (36, 36)   # logged as tmpl=/error; 500 by design

def test_loading_a_run_twice_replaces_it(db):
    load_run(db, RUN)
    assert db.execute("SELECT COUNT(*) FROM endpoint_load").fetchone()[0] == 16

def test_actuator_agrees_with_the_endpoint_nodes(db):
    assert check_mappings(db, RUN) == (set(), set())

def test_path_matcher():
    match = path_matcher({"/owners", "/owners/{ownerId}", "/owners/{ownerId}/edit"})
    assert match("/owners/7") == "/owners/{ownerId}"
    assert match("/owners/7/edit") == "/owners/{ownerId}/edit"
    assert match("/vets") is None
