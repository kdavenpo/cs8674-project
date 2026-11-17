from pathlib import Path

import pytest

from analysis.cluster import cluster_all, leiden, place_superclasses
from analysis.graphs import graph_nodes, static_graph
from loader.db import connect
from loader.load_dynamic import load_run
from loader.load_static import (
    load_calls, load_endpoints, load_nodes, load_persists, load_tables, load_types, read_facts,
)

DATA = Path(__file__).resolve().parent.parent / "data"
FACTS = read_facts(DATA / "static" / "2026-11-07" / "facts.json")
RUN = DATA / "dynamic" / "2026-10-25-run1"
E = "endpoint:clinic-core:"


@pytest.fixture(scope="module")
def db():
    con = connect(":memory:")
    load_nodes(con, FACTS)
    load_calls(con, FACTS)
    for load in (load_types, load_tables, load_persists, load_endpoints):
        load(con, FACTS)
    load_run(con, RUN)
    yield con
    con.close()

@pytest.fixture(scope="module")
def result(db):
    return cluster_all(db, RUN.name)

def cluster_of(clusters, node):
    return next(set(m) for m in clusters if node in m)

# --- the parts, on a small made-up input ---

def test_superclass_follows_its_subclasses():
    clusters = [["a", "b"], ["c"], ["S"], ["T"]]
    extends = [("a", "S"), ("b", "S"), ("c", "S"), ("S", "T")]   # T is the superclass of S
    placed, moved = place_superclasses(clusters, extends)
    assert placed == [["S", "T", "a", "b"], ["c"]]
    assert moved == ["S", "T"]

# --- PetClinic ---

def test_every_node_in_exactly_one_cluster(db, result):
    nodes = sorted(graph_nodes(db))
    for decomp_id in ("C0", "C1", "C2"):
        rows = db.execute("SELECT node_id FROM assignment WHERE decomp_id = ?", (decomp_id,)).fetchall()
        assert sorted(r[0] for r in rows) == nodes
        assert sorted(n for m in result[decomp_id] for n in m) == nodes

def test_starting_system_is_the_two_services(db, result):
    labels = dict(db.execute("SELECT label, COUNT(*) FROM assignment a JOIN cluster c "
                             "USING (decomp_id, cluster_id) WHERE decomp_id = 'C0' GROUP BY label"))
    assert labels == {"service:clinic-core": 26, "service:vets": 4}

def test_leiden_is_reproducible(db):
    nodes, edges = static_graph(db)
    assert leiden(nodes, edges) == leiden(nodes, edges)

def test_superclasses_with_most_of_their_subclasses(db, result):
    extends = db.execute("SELECT src_node, dst_node FROM edge_fact WHERE edge_type = 'extends'").fetchall()
    for decomp_id in ("C1", "C2"):
        for sup in {s for _, s in extends}:
            subs = {c for c, s in extends if s == sup}
            here = len(subs & cluster_of(result[decomp_id], sup))
            assert all(here >= len(subs & set(m)) for m in result[decomp_id])

def test_home_and_error_pages_stand_alone(result):
    for decomp_id in ("C1", "C2"):
        for endpoint in (E + "GET /", E + "GET /oups"):
            assert cluster_of(result[decomp_id], endpoint) == {endpoint}         # DECISIONS 14

def test_running_again_replaces_the_decompositions(db, result):
    cluster_all(db, RUN.name)
    assert db.execute("SELECT COUNT(*) FROM decomposition").fetchone()[0] == 3
    assert db.execute("SELECT COUNT(*) FROM assignment").fetchone()[0] == 3 * 30

def test_seed_check_reports_how_close_other_seeds_come(db, result):
    import json
    params = json.loads(db.execute("SELECT params_json FROM decomposition WHERE decomp_id = 'C1'").fetchone()[0])
    assert params["seeds_matching"] == "10/10"
    assert (params["seeds_jaccard_mean"], params["seeds_jaccard_min"]) == (1.0, 1.0)
