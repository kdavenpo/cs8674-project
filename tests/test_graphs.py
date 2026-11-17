from pathlib import Path

import pytest

from analysis.graphs import dynamic_graph, graph_nodes, owners, pair, reached, static_graph
from loader.db import connect
from loader.load_dynamic import load_run
from loader.load_static import (
    analyzed, load_calls, load_endpoints, load_http, load_messaging, load_nodes, load_persists, load_tables,
    load_types, read_facts,
)

DATA = Path(__file__).resolve().parent.parent / "data"
FACTS = read_facts(DATA / "static" / "2026-11-07" / "facts.json")
RUN = DATA / "dynamic" / "2026-10-25-run1"
P = "org.springframework.samples.petclinic."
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

def isolated(nodes, edges):
    linked = {n for p in edges for n in p}
    return {n.removeprefix(P) for n in nodes if n not in linked}

def services(db):
    return dict(db.execute("SELECT node_id, parent_service FROM node"))

def test_controllers_replaced_by_their_endpoints(db):
    nodes = graph_nodes(db)
    assert len(nodes) == 30                                         # 14 classes + 16 endpoints
    assert P + "owner.OwnerController" not in nodes
    assert E + "GET /owners" in nodes
    assert static_graph(db)[0] == dynamic_graph(db, RUN.name)[0] == nodes

def test_static_pairs(db):
    nodes, edges = static_graph(db)
    assert len(edges) == 62
    # references 0.2 + uses 0.6 + calls 0.8; counts are ignored
    assert edges[pair(P + "owner.Owner", P + "owner.Pet")] == pytest.approx(1.6)
    # the @ModelAttribute hook (findOwner) goes with every OwnerController endpoint
    assert edges[pair(E + "GET /owners/new", P + "owner.OwnerRepository")] == pytest.approx(0.8)
    # the initPetBinder hook creates the validator for every PetController endpoint (DECISIONS 38)
    assert edges[pair(E + "GET /owners/{ownerId}/pets/new", P + "owner.PetValidator")] == pytest.approx(0.8)
    # calls inside a controller are left out, so endpoints link only through classes
    assert not [p for p in edges if all(n.startswith("endpoint:") for n in p)]
    # the three superclasses are linked only by extends (weight 0); home and error pages by nothing
    assert isolated(nodes, edges) == {
        "model.BaseEntity", "model.NamedEntity", "model.Person", E + "GET /", E + "GET /oups",
    }

def test_static_crossing_pair_is_the_shared_table(db):
    _, edges = static_graph(db)
    svc = services(db)
    crossing = {p: w for p, w in edges.items() if svc[p[0]] != svc[p[1]]}
    assert crossing == {pair(P + "vet.Vet", P + "vets.model.Vet"): pytest.approx(1.0)}

def test_dynamic_pairs(db):
    nodes, edges = dynamic_graph(db, RUN.name)
    assert len(edges) == 166
    assert all(0 < w <= 1 for w in edges.values())
    assert isolated(nodes, edges) == {E + "GET /", E + "GET /oups"}
    svc = services(db)
    assert not [p for p in edges if svc[p[0]] != svc[p[1]]]     # no traffic crosses services

def test_dynamic_unknown_run(db):
    with pytest.raises(ValueError):
        dynamic_graph(db, "no-such-run")

        

def test_the_run_reached_every_node(db):
    # so scoring over the nodes the run reached (DECISIONS 56) leaves the pilot's results as they were
    assert reached(db, RUN.name).keys() == set(graph_nodes(db))

def test_another_services_handler_belongs_to_its_own_endpoint():
    # Cargo's select itinerary reaches pathfinder's handler over HTTP; the handler still runs as
    # GET /paths, in pathfinder (DECISIONS 57)
    facts = read_facts(DATA / "static" / "2026-11-15" / "facts.json")
    con = connect(":memory:")
    load_nodes(con, facts)
    load_calls(con, facts)
    load_messaging(con, facts)
    load_http(con, facts, analyzed(facts))
    for load in (load_types, load_tables, load_persists, load_endpoints):
        load(con, facts)
    handler = "com.pathfinder.web.PathController::findShortestPath(java.lang.String,java.lang.String,java.util.Map)"
    assert owners(con)[handler] == ["endpoint:pathfinder:GET /paths"]
