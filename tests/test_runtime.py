from pathlib import Path

import pytest

from analysis.cluster import cluster_all
from analysis.metrics import score_all
from analysis.runtime import calls_by_endpoint, estimate_all, remote_calls
from loader.db import connect
from loader.load_dynamic import load_run
from loader.load_static import (
    load_calls, load_endpoints, load_nodes, load_persists, load_tables, load_types,
)

DATA = Path(__file__).resolve().parent.parent / "data"
SNAPSHOT = DATA / "static" / "2026-10-18"
BYTECODE = DATA / "bytecode" / "2026-10-25"
RUN = DATA / "dynamic" / "2026-10-25-run1"
E = "endpoint:clinic-core:"

def test_remote_calls_by_hand():
    calls = [("e", "a"), ("a", "b"), ("b", "c")]
    assert remote_calls({"e": 0, "a": 0, "b": 1, "c": 1}, calls) == 1     # only a -> b crosses
    assert remote_calls({"e": 0, "a": 1, "b": 2, "c": 2}, calls) == 2

@pytest.fixture(scope="module")
def db():
    con = connect(":memory:")
    load_nodes(con, SNAPSHOT)
    load_calls(con, SNAPSHOT, BYTECODE)
    for load in (load_types, load_tables, load_persists, load_endpoints):
        load(con, SNAPSHOT)
    load_run(con, RUN)
    cluster_all(con, RUN.name)
    yield con
    con.close()

@pytest.fixture(scope="module")
def estimated(db):
    return estimate_all(db, RUN.name)

def test_starting_system_makes_no_remote_calls(estimated):
    per_endpoint, per_request = estimated
    assert len(per_endpoint["C0"]) == 16
    assert set(per_endpoint["C0"].values()) == {0}       # no call crosses clinic-core and vets
    assert per_request["C0"] == 0   

def test_results_saved_and_kept_when_metrics_rerun(db, estimated):
    # 3 decompositions x (16 endpoints + 1 per-request figure)
    count = "SELECT COUNT(*) FROM metric_result WHERE metric IN ('remote_calls', 'remote_calls_per_request')"
    assert db.execute(count).fetchone()[0] == 51
    score_all(db, RUN.name)
    estimate_all(db, RUN.name)
    assert db.execute(count).fetchone()[0] == 51
    assert db.execute("SELECT COUNT(*) FROM metric_result").fetchone()[0] == 51 + 28

