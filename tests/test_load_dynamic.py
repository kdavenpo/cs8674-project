from pathlib import Path

import pytest

from loader.db import connect
from analysis.graphs import reached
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
    assert match("/dddsample/owners/7") == "/owners/{ownerId}"   # a context path is dropped


# --- DECISIONS 37: request IDs, on a made-up run of Cargo Tracking's starting system. Two requests
#   from outside; one of them, select itinerary, calls pathfinder's GET /paths twice.

CARGO_FACTS = read_facts(DATA / "static" / "2026-11-15" / "facts.json")
WHEN = "[17/Nov/2026:10:00:01 -0500]"
CARGO_LOGS = {
    "access-cargo-core.2026-11-17.log": [
        f'{WHEN} "GET /dddsample/admin/selectItinerary?trackingId=A1 HTTP/1.1" 200 90000 tmpl=/admin/selectItinerary rid=r1 in=-',
        f'{WHEN} "GET /dddsample/admin/list HTTP/1.1" 200 8000 tmpl=/admin/list rid=r2 in=-',
        f'{WHEN} "GET /dddsample/admin/show?trackingId=X HTTP/1.1" 500 2000 tmpl=/error rid=r3 in=-',
    ],
    "access-pathfinder.2026-11-17.log": [
        f'{WHEN} "GET /paths?origin=CNHKG&destination=USNYC HTTP/1.1" 200 3000 tmpl=/paths rid=r1 in=r1',
        f'{WHEN} "GET /paths?origin=CNHKG&destination=USNYC HTTP/1.1" 200 3000 tmpl=/paths rid=r1 in=r1',
    ],
}

@pytest.fixture
def cargo_db(tmp_path):
    for name, lines in CARGO_LOGS.items():
        (tmp_path / name).write_text("\n".join(lines) + "\n", encoding="utf-8")
    (tmp_path / "locust_stats_history.csv").write_text("Timestamp\n1794927600\n1794927660\n", encoding="utf-8")
    con = connect(":memory:")
    load_nodes(con, CARGO_FACTS)
    load_endpoints(con, CARGO_FACTS)
    skipped = load_run(con, tmp_path)
    yield con, tmp_path.name, skipped
    con.close()

def test_calls_from_another_service_are_not_load_from_outside(cargo_db):
    con, run, skipped = cargo_db
    load = dict(con.execute("SELECT endpoint, num_requests FROM endpoint_load WHERE run_id = ?", (run,)))
    assert load == {"endpoint:cargo-core:ANY /admin/selectItinerary": 1,
                    "endpoint:cargo-core:ANY /admin/list": 1,
                    "endpoint:cargo-core:ANY /admin/show": 1}   # the error page, by its path without /dddsample
    assert not skipped

def test_calls_from_another_service_count_for_the_request_they_serve(cargo_db):
    con, run, _ = cargo_db
    assert con.execute("SELECT caller_endpoint, callee_endpoint, calls, fanout FROM endpoint_call "
                       "WHERE run_id = ?", (run,)).fetchall() == [
        ("endpoint:cargo-core:ANY /admin/selectItinerary", "endpoint:pathfinder:GET /paths", 2, 2.0)]

def test_an_endpoint_another_service_calls_is_reached_by_the_requests_that_call_it(cargo_db):
    con, run, _ = cargo_db
    assert reached(con, run)["endpoint:pathfinder:GET /paths"] == {"endpoint:cargo-core:ANY /admin/selectItinerary"}
