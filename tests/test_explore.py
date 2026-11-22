from pathlib import Path

import pytest

from analysis.cluster import cluster_all
from analysis.explore import Study, goals_served, latest_run, moves_file, positions, spanning, teams
from analysis.metrics import score_all
from analysis.reconcile import build
from analysis.runtime import estimate_all
from loader.db import connect
from loader.load_dynamic import load_run
from loader.load_static import (
    load_calls, load_endpoints, load_nodes, load_persists, load_tables, load_types, read_facts,
)

DATA = Path(__file__).resolve().parent.parent / "data"
FACTS = read_facts(DATA / "static" / "2026-11-07" / "facts.json")
RUN = DATA / "dynamic" / "2026-10-25-run1"
COST = DATA / "dynamic" / "2026-11-08-remote-call" / "summary.json"
E = "endpoint:clinic-core:"

def test_spanning_by_hand():
    team = {"a": "core", "b": "core", "c": "vets"}
    assert spanning({"a": 0, "b": 1, "c": 1}, team) == {1: ["core", "vets"]}
    assert spanning({"a": 0, "b": 0, "c": 1}, team) == {}

@pytest.fixture(scope="module")
def db_path(tmp_path_factory):
    path = tmp_path_factory.mktemp("explore") / "project.db"
    con = connect(path)
    load_nodes(con, FACTS)
    load_calls(con, FACTS)
    for load in (load_types, load_tables, load_persists, load_endpoints):
        load(con, FACTS)
    load_run(con, RUN)
    cluster_all(con, RUN.name)
    score_all(con, RUN.name)
    estimate_all(con, RUN.name)
    con.commit()
    con.close()
    return path

@pytest.fixture(scope="module")
def study(db_path):
    return Study(db_path, RUN.name, COST)

def test_teams_are_the_starting_services(study):
    assert study.teams[E + "GET /owners"] == "clinic-core"
    assert study.teams["endpoint:vets:GET /vets"] == "vets"
    assert spanning(study.saved("C0"), study.teams) == {}
    assert study.score(study.saved("C0"))["services spanning teams"] == 0

def test_scores_match_the_saved_metrics(study):
    saved = {(d, m, s): v for d, m, s, v in study.con.execute(
        "SELECT decomp_id, metric, scope, value FROM metric_result")}
    for d in ("C1", "C2"):
        got = study.score(study.saved(d))
        assert got["SM, code"] == pytest.approx(saved[d, "SM", "static"])
        assert got["ICP, traffic"] == pytest.approx(saved[d, "ICP", "dynamic"])
        assert got["remote calls per request"] == pytest.approx(saved[d, "remote_calls_per_request", "dynamic"])
    assert study.score(study.saved("C0"))["estimated p95 (ms)"] == pytest.approx(60.9, abs=0.1)

def test_positions_are_computed_once_and_kept(study):
    again = positions(study.con, study.nodes, study.static)
    assert again == study.positions    
    assert len(study.positions) == 30

def test_c3_is_built_without_saving(study):
    move = {"node": "GET /owners", "to": "new", "reason": "test", "guidance": "followed"}
    start, _, c3, log, _, _ = build(study.con, [move])
    assert start == "C1" and len(log) == 1 and c3[E + "GET /owners"] == "new-1"    
    assert not study.saved("C3")

def test_goals_served_needs_every_metric_of_a_goal_to_agree():
    helps, hurts = goals_served({"SM, code": 0.01, "ICP, code": -0.02, "SM, traffic": -0.01, "ICP, traffic": 0.0,
                                 "remote calls per request": 0.5, "services": 0})
    assert helps == ["independent teams", "independent releases"]
    assert hurts == ["fast responses", "scaling busy parts", "containing failures"]


def test_one_moves_file_per_system():
    # the pilot keeps its file; another system's is named after its database
    assert moves_file("data/project.db") == Path("moves/petclinic_c3.csv")
    assert moves_file("data/cargo.db") == Path("moves/cargo_c3.csv")


def test_latest_run_comes_from_the_database(db_path):
    assert latest_run(db_path) == RUN.name
