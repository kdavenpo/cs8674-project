from pathlib import Path

import pytest

from analysis.cluster import cluster_all
from analysis.guidance import mates, placement, suggestions
from analysis.metrics import saved
from analysis.runtime import run_stats
from loader.db import connect
from loader.load_dynamic import load_run
from loader.load_static import (
    load_calls, load_endpoints, load_nodes, load_persists, load_tables, load_types, read_facts,
)

DATA = Path(__file__).resolve().parent.parent / "data"
FACTS = read_facts(DATA / "static" / "2026-11-07" / "facts.json")
RUN = DATA / "dynamic" / "2026-10-25-run1"

# --- placement, on a small made-up decomposition ---

def test_placement_follows_the_service_mates():
    c3 = {"a": 0, "b": 0, "c": 1, "d": 1}
    parent = {"a": 5, "c": 5, "d": 5, "b": 6}          # in the parent, a sits with c and d
    assert placement(c3, parent, "a") == 1
    assert placement(c3, {"a": 7, "b": 6, "c": 6, "d": 6}, "a") == "new"     # alone in the parent
    assert placement({"a": 9, "b": 0}, {"a": 7, "b": 6}, "a") == 9          # and already alone in C3
    assert mates(parent, "a") == {"c", "d"}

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
def load(db):
    return {e: s[0] for e, s in run_stats(db, RUN.name).items()}

def suggested(db, start, load):
    return {r["node"]: (r["to"], r["rule"][0]) for r in suggestions(db, saved(db, start), start, load)
            if r["status"] == "suggested"}

def test_from_c1(db, load):
    got = suggested(db, "C1", load)
    assert got["GET /owners"] == ("new", "2")                                  # busy, and alone in C2
    assert got["POST /owners/{ownerId}/pets/{petId}/visits/new"][1] == "1"     # C2 keeps its writes local
    assert not {"BaseEntity", "NamedEntity", "Person"} & got.keys()            # superclasses follow subclasses
    assert len(got) == 8

def test_from_c2_nothing_to_suggest(db, load):
    assert suggested(db, "C2", load) == {}
