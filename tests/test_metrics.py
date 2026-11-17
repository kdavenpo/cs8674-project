from pathlib import Path

import pytest

from analysis.cluster import cluster_all
from analysis.metrics import icp, jaccard, score_all, sm, sm_parts, split_controllers, within
from loader.db import connect
from loader.load_dynamic import load_run
from loader.load_static import (
    load_calls, load_endpoints, load_nodes, load_persists, load_tables, load_types, read_facts,
)

DATA = Path(__file__).resolve().parent.parent / "data"
FACTS = read_facts(DATA / "static" / "2026-11-07" / "facts.json")
RUN = DATA / "dynamic" / "2026-10-25-run1"

# --- the formulas, on a small made-up graph worked out by hand ---
#   a - b - c - d, every edge weight 1; services {a, b} and {c, d}
EDGES = {("a", "b"): 1.0, ("b", "c"): 1.0, ("c", "d"): 1.0}
TWO = {"a": 0, "b": 0, "c": 1, "d": 1}

def test_sm_by_hand():
    # cohesion (1/4 + 1/4) / 2 = 0.25; coupling 1 / (2 * 2 * 2) / 1 pair = 0.125
    assert sm(TWO, EDGES) == pytest.approx(0.125)
    # one service: cohesion only, 3 / 4^2
    assert sm({n: 0 for n in "abcd"}, EDGES) == pytest.approx(3 / 16)

def test_icp_by_hand():
    assert icp(TWO, EDGES) == pytest.approx(1 / 3)          # only b - c crosses
    assert icp({n: 0 for n in "abcd"}, EDGES) == 0

def test_jaccard_by_hand():
    other = {"a": 0, "b": 0, "c": 0, "d": 1}
    # together in TWO: ab, cd; in other: ab, ac, bc; both: ab; either: 4 pairs
    assert jaccard(TWO, other) == pytest.approx(1 / 4)
    assert jaccard(TWO, TWO) == 1

# --- PetClinic ---

@pytest.fixture(scope="module")
def db():
    con = connect(":memory:")
    load_nodes(con, FACTS)
    load_calls(con, FACTS)
    for load in (load_types, load_tables, load_persists, load_endpoints):
        load(con, FACTS)
    load_run(con, RUN)
    cluster_all(con, RUN.name)
    yield con
    con.close()

@pytest.fixture(scope="module")
def scored(db):
    return score_all(db, RUN.name)

def test_results_saved(db, scored):
    # 3 decompositions x (2 graphs x 2 metrics + controllers split) + Jaccard C1-C2
     assert db.execute("SELECT COUNT(*) FROM metric_result").fetchone()[0] == 28

def test_starting_system(db, scored):
    rows, decomps = scored
    value = {(d, m, s): v for d, m, s, v in rows}
    # no traffic crosses clinic-core and vets; the only static link is the shared vets table
    assert value["C0", "ICP", "dynamic"] == 0
    assert 0 < value["C0", "ICP", "static"] < 0.05
    assert split_controllers(db, decomps["C0"]) == []

def test_running_again_replaces_the_results(db, scored):
    score_all(db, RUN.name)
    assert db.execute("SELECT COUNT(*) FROM metric_result").fetchone()[0] == 28

def test_sm_parts_by_hand():
    # the same toy graph: cohesion (1/4 + 1/4) / 2 = 0.25; coupling 1 / (2 * 2 * 2) / 1 pair = 0.125
    assert sm_parts(TWO, EDGES) == pytest.approx((0.25, 0.125))
    # one service: cohesion 3 / 16, no coupling
    assert sm_parts({n: 0 for n in "abcd"}, EDGES) == pytest.approx((3 / 16, 0.0))    
    

def test_within_by_hand():
    # e reached no request: it and its edge are left out
    assert within({"a", "b", "c", "d"}, {**TWO, "e": 2}, {**EDGES, ("d", "e"): 1.0}) == (TWO, EDGES)
    assert within({"a"}, TWO) == {"a": 0}
