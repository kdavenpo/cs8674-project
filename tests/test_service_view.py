from pathlib import Path

import pytest

from analysis.cluster import cluster_all
from analysis.graphs import data_objects, graph_nodes, methods, stays_local
from analysis.metrics import saved
from analysis.service_view import api, build_spec, clients, crossing_calls, data, members, needed_classes, short
from loader.db import connect 
from loader.load_dynamic import load_run
from loader.load_static import (
    load_calls, load_endpoints, load_nodes, load_persists, load_tables, load_types, read_facts,
)

DATA = Path(__file__).resolve().parent.parent / "data"
FACTS = read_facts(DATA / "static" / "2026-11-07" / "facts.json")
RUN = DATA / "dynamic" / "2026-10-25-run1"
P = "org.springframework.samples.petclinic."
E = "endpoint:clinic-core:"


def test_short_names():
    assert short(P + "owner.Owner::getPet(java.lang.String,boolean)", {}) == "Owner.getPet(String, boolean)"
    assert short(P + "owner.Pet::" + P + "owner.Pet()", {}) == "Pet.Pet()"
    assert short(P + "owner.Owner", {P + "owner.Owner": "Owner"}) == "Owner"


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


def test_members_partition_the_graph(db):
    c2 = saved(db, "C2")
    found = []
    for service in set(c2.values()):
        endpoints, classes = members(db, c2, service)
        found += [n for n, _ in endpoints] + classes
    assert sorted(found) == graph_nodes(db)
    endpoints, _ = members(db, c2, c2[E + "GET /owners"])
    assert endpoints == [(E + "GET /owners", 572)]


def test_starting_system_has_no_api_and_shares_only_the_vets_table(db):
    c0 = saved(db, "C0")
    for service in set(c0.values()):
        assert api(db, c0, service) == [] and clients(db, c0, service) == []
    shared = {t for s in set(c0.values()) for t, use in data(db, c0, s).items() if len(use) > 1}
    assert shared == {"table:vets"}


def test_every_crossing_call_is_one_service_api_and_another_clients(db):
    c2 = saved(db, "C2")
    calls = crossing_calls(db, c2)
    assert calls and all(a != b for a, b, *_ in calls)
    services = set(c2.values())
    assert sorted(c for s in services for c in api(db, c2, s)) == sorted(calls)
    assert sorted(c for s in services for c in clients(db, c2, s)) == sorted(calls)

def test_the_runtime_estimates_remote_calls_appear_in_the_service_view(db):
    # every call the runtime estimate counts as remote (analysis.runtime) is a call between
    # the same two services here; the view also lists calls no request reaches
    from analysis.runtime import calls_by_endpoint
    for d in ("C1", "C2"):
        m = saved(db, d)
        counted = {(m[a], m[b]) for calls in calls_by_endpoint(db).values() for a, b in calls if m[a] != m[b]}
        assert counted and counted <= {(a, b) for a, b, *_ in crossing_calls(db, m)}   

        

def test_calls_to_data_objects_stay_local(db):
    # an entity's method (Pet.isNew) never crosses services, whatever the boundaries (DECISIONS 45)
    parent, data = methods(db), data_objects(db)
    assert P + "owner.Pet" in data and P + "model.BaseEntity" in data
    assert stays_local(P + "owner.Pet::isNew()", parent, data)
    assert not stays_local(P + "owner.OwnerRepository::findPetTypes()", parent, data)


def test_build_spec_lists_every_service_and_the_shared_library(db):
    membership = saved(db, "C1")
    spec = build_spec(db, "C1", membership)
    assert spec.count("\n## service ") == len(set(membership.values()))
    shared = needed_classes(db, membership)
    assert P + "owner.Pet" in shared and P + "model.NamedEntity" in shared    # a shared class's superclass too
    assert "Pet.isNew()" not in spec
