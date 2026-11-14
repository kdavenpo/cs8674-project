import json
from pathlib import Path
import pytest

from analysis.cluster import cluster_all
from analysis.metrics import score_all
from analysis.reconcile import agrees_with, apply_moves, clean_up, read_moves, reconcile, starting_parent
from analysis.runtime import estimate_all
from loader.db import connect
from loader.load_dynamic import load_run
from loader.load_static import (
    load_calls, load_endpoints, load_nodes, load_persists, load_tables, load_types, read_facts,
)

DATA = Path(__file__).resolve().parent.parent / "data"
FACTS = read_facts(DATA / "static" / "2026-11-07" / "facts.json")
RUN = DATA / "dynamic" / "2026-10-25-run1"
E = "endpoint:clinic-core:"
P = "org.springframework.samples.petclinic."

# --- the parts, on small made-up inputs ---

def test_starting_parent_uses_the_average_sm_and_a_tie_goes_to_c1():
    sm = {("C1", "static"): 0.08, ("C1", "dynamic"): 0.02, ("C2", "static"): 0.04, ("C2", "dynamic"): 0.07}
    assert starting_parent(sm)[0] == "C2"                   # 0.055 against 0.050
    tie = {("C1", "static"): 0.05, ("C1", "dynamic"): 0.05, ("C2", "static"): 0.04, ("C2", "dynamic"): 0.06}
    assert starting_parent(tie)[0] == "C1"

NODES = {"e1": "e1", "e2": "e2", "A": "A", "B": "B"}
START = {"e1": 0, "e2": 1, "A": 0, "B": 1}

def move(node, to, guidance="followed"):
    return {"node": node, "to": to, "reason": "test", "guidance": guidance}

def test_moves_apply_in_order():
    c3, log = apply_moves(START, [move("e2", "A"), move("B", "new")], NODES)
    assert c3 == {"e1": 0, "e2": 0, "A": 0, "B": "new-2"}
    assert [(n, before, after) for n, before, after, _ in log] == [("e2", 1, 0), ("B", 1, "new-2")]

def test_a_move_that_changes_nothing_is_an_error():
    with pytest.raises(ValueError):
        apply_moves(START, [move("e2", "B")], NODES)
    with pytest.raises(ValueError):
        apply_moves(START, [move("X", "A")], NODES)

def test_moves_file_needs_a_reason_and_a_guidance_answer(tmp_path):
    path = tmp_path / "moves.csv"
    path.write_text("node,to,reason,guidance\ne2,A,,followed\n", encoding="utf-8")
    with pytest.raises(ValueError):
        read_moves(path)
    path.write_text("node,to,reason,guidance\ne2,A,because,maybe\n", encoding="utf-8")
    with pytest.raises(ValueError):
        read_moves(path)

def test_a_service_with_no_endpoint_merges_into_the_service_that_persists_it_most():
    membership = {"e1": 0, "R1": 0, "e2": 1, "R2": 1, "X": 2}
    persists = [("R1", "X", 1), ("R2", "X", 3)]             # service 1 writes X more
    types = {"e1": "endpoint", "e2": "endpoint", "R1": "class", "R2": "class", "X": "entity"}
    c3, merged, flagged = clean_up(membership, {"e1", "e2"}, persists, types)
    assert c3["X"] == 1 and merged == [(2, 1)] and flagged == []

def test_a_lone_class_that_nothing_persists_is_flagged():
    types = {"e1": "endpoint", "A": "class", "V": "class"}
    c3, merged, flagged = clean_up({"e1": 0, "A": 0, "V": 1}, {"e1"}, [], types)
    assert c3["V"] == 1 and merged == []
    assert [s for s, _ in flagged] == [1, 1]                # no endpoint, and one class

def test_agrees_with():
    c1 = {"n": 0, "a": 0, "b": 1}
    c2 = {"n": 1, "a": 0, "b": 1}
    assert agrees_with("n", {"n": 1, "a": 0, "b": 1}, {"C1": c1, "C2": c2}) == "C2"
    assert agrees_with("n", {"n": 2, "a": 0, "b": 1}, {"C1": c1, "C2": c2}) == "neither"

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
    score_all(con, RUN.name)
    yield con
    con.close()

@pytest.fixture(scope="module")
def built(db, tmp_path_factory):
    path = tmp_path_factory.mktemp("c3") / "moves.csv"
    path.write_text("node,to,reason,guidance\n"
                    "GET /owners/{ownerId}/pets/{petId}/visits/new,Pet,test,followed\n", encoding="utf-8")
    return reconcile(db, path)

def test_c3_starts_from_c1_and_keeps_both_parents(db, built):
    assert built[0] == "C1"
    parents = {p for p, in db.execute("SELECT parent_decomp_id FROM decomp_parent WHERE decomp_id = 'C3'")}
    assert parents == {"C1", "C2"}
    moved = dict(db.execute("SELECT node_id, cluster_id FROM assignment WHERE decomp_id = 'C3'"))
    assert moved[E + "GET /owners/{ownerId}/pets/{petId}/visits/new"] == moved[P + "owner.Pet"]
    assert db.execute("SELECT COUNT(*) FROM annotation WHERE kind = 'c3_move'").fetchone()[0] == 1

def test_c3_is_scored_and_estimated(db, built):
    rows, decomps = score_all(db, RUN.name)
    assert "C3" in decomps and {m for d, m, _, _ in rows if d == "C3"} >= {"SM", "ICP", "jaccard_C1", "jaccard_C2"}
    per_endpoint, per_request = estimate_all(db, RUN.name)
    assert set(per_request) == {"C0", "C1", "C2", "C3"}

def test_c3_can_start_from_the_other_parent(db, built, tmp_path):
    path = tmp_path / "moves.csv"
    path.write_text("node,to,reason,guidance\n", encoding="utf-8")
    assert reconcile(db, path, "C2")[0] == "C2"
    params = json.loads(db.execute("SELECT params_json FROM decomposition WHERE decomp_id = 'C3'").fetchone()[0])
    assert (params["starting_parent"], params["rule_picks"]) == ("C2", "C1")

def test_clustering_again_drops_c3(db, built):
    cluster_all(db, RUN.name)
    assert db.execute("SELECT COUNT(*) FROM decomposition WHERE decomp_id = 'C3'").fetchone()[0] == 0
    assert db.execute("SELECT COUNT(*) FROM annotation WHERE kind = 'c3_move'").fetchone()[0] == 0    
