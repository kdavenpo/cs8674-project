from pathlib import Path

import pytest 

from loader.db import connect 
from loader.load_static import (
    data_kind, load_calls, load_endpoints, load_nodes, load_persists, load_tables, load_types, read_facts,
)

FACTS = read_facts(Path(__file__).resolve().parent.parent / "data" / "static" / "2026-11-07" / "facts.json")

@pytest.fixture
def db():
    con = connect(":memory:")
    load_nodes(con, FACTS)
    yield con 
    con.close() 

def count(db, node_type):
    return db.execute("SELECT COUNT(*) FROM node WHERE node_type = ?", (node_type,)).fetchone()[0]

def test_node_counts(db):
    assert count(db, "service") == 2
    assert count(db, "class") + count(db, "entity") == 20   # 28 compiled minus 8 excluded
    assert count(db, "entity") == 7
    # 92 written in the classes, 35 inherited from an analyzed superclass (DECISIONS 3), and
    # 12 constructors javac adds where the source has none
    assert count(db, "method") == 139

def test_excluded_classes_are_the_memos_six_and_the_vets_settings(db):
    # with test_node_counts (20 of 28 kept), this shows the rule excludes exactly these eight:
    # memo 5.2's six, and the @ConfigurationProperties class with the record nested in it
    # (DECISIONS 38), which the analyzer did not list
    excluded = {"PetClinicApplication", "PetClinicRuntimeHints", "CacheConfiguration",
                "WebConfiguration", "VetsServiceApplication", "CacheConfig",
                "VetsProperties", "VetsProperties$Cache"}
    names = {row[0] for row in db.execute("SELECT name FROM node")}
    assert not names & excluded

def test_each_service_has_its_own_vet_entity(db):
    rows = db.execute(
        "SELECT parent_service FROM node WHERE name = 'Vet' AND node_type = 'entity' ORDER BY 1"
    ).fetchall()
    assert rows == [("service:clinic-core",), ("service:vets",)]

@pytest.fixture
def calls_db(db):
    load_calls(db, FACTS)   
    return db 

def short(name):
    return name.removeprefix("org.springframework.samples.petclinic.")

def test_call_counts(calls_db):
    rows = {provenance: (n, total) for provenance, n, total in calls_db.execute(
        "SELECT provenance, COUNT(*), SUM(value) FROM edge_fact WHERE edge_type = 'calls' GROUP BY provenance")} 
    # the analyzer's 43 rows and 46 call sites, plus 5 constructor calls (DECISIONS 38)
    assert rows["bytecode"] == (48, 51)
    assert rows["DECISIONS 3: receiver's class"] == (28, 32)
    assert rows["memo 5.3: inherited from outside the analyzed classes"] == (6, 6)

def test_inherited_calls_go_to_the_held_repository(calls_db):
    pairs = {(short(caller), short(repo)) for caller, repo in calls_db.execute(
        "SELECT n.parent_class, e.dst_node FROM edge_fact e JOIN node n ON n.node_id = e.src_node "
        "WHERE e.provenance LIKE 'memo 5.3%'")}
    assert pairs == {
        ("owner.OwnerController", "owner.OwnerRepository"),
        ("owner.PetController", "owner.OwnerRepository"),
        ("owner.VisitController", "owner.OwnerRepository"),
        ("vets.web.VetResource", "vets.model.VetRepository"),
    }

def test_inherited_calls_count_against_the_receiver(calls_db):
    pairs = edge_pairs(calls_db, "calls")
    superclasses = {"model.BaseEntity", "model.NamedEntity", "model.Person"}
    assert {(s, d) for s, d in pairs if d in superclasses and s != d} == set()
    # visit.getVet().getId(): the receiver is the vet, which the declaring class hid
    assert ("owner.VisitController", "vet.Vet") in pairs

def test_no_call_crosses_services(calls_db):
    crossing = calls_db.execute(
        "SELECT COUNT(*) FROM edge_fact e "
        "JOIN node s ON s.node_id = e.src_node JOIN node d ON d.node_id = e.dst_node "
        "WHERE e.edge_type = 'calls' AND s.parent_service <> d.parent_service").fetchone()[0]
    assert crossing == 0

@pytest.fixture
def types_db(db):
    load_types(db, FACTS)
    return db 

def edge_pairs(db, edge_type):
    """Class-level (source, destination) pairs for one edge type, short names."""
    return{(short(s), short(d)) for s, d in db.execute(
        "SELECT s.parent_class, d.parent_class FROM edge_fact e "
        "JOIN node s ON s.node_id = e.src_node JOIN node d ON d.node_id = e.dst_node "
        "WHERE e.edge_type = ?", (edge_type,))}

def test_type_edge_counts(types_db):
    rows = dict(types_db.execute(
        "SELECT edge_type, COUNT(*) FROM edge_fact GROUP BY edge_type"))
    assert rows == {"uses": 51, "references": 5, "extends": 7}
    assert len(edge_pairs(types_db, "uses")) == 21 

def test_references_read_generic_fields(types_db):
    assert edge_pairs(types_db, "references") == {
        ("owner.Owner", "owner.Pet"),                   # List<Pet>
        ("owner.Pet", "owner.PetType"),
        ("owner.Pet", "owner.Visit"),                   # Set<Visit>
        ("owner.Visit", "vet.Vet"),                     # modification A
        ("vets.model.Vet", "vets.model.Specialty"),     # Set<Specialty>
    }

def test_extends_edges(types_db):
    assert edge_pairs(types_db, "extends") == {
        ("model.NamedEntity", "model.BaseEntity"),
        ("model.Person", "model.BaseEntity"),
        ("owner.Owner", "model.Person"),
        ("owner.Pet", "model.NamedEntity"),
        ("owner.PetType", "model.NamedEntity"),
        ("owner.Visit", "model.BaseEntity"),
        ("vet.Vet", "model.Person"),
    }

@pytest.fixture
def tables_db(db):
    load_tables(db, FACTS)
    return db

def test_table_nodes(tables_db):
    tables = {row[0] for row in tables_db.execute("SELECT name FROM node WHERE node_type = 'table'")}
    assert tables == {"owners", "pets", "types", "visits", "vets", "specialties", "vet_specialties"}
    rows = tables_db.execute("SELECT COUNT(*) FROM edge_fact WHERE measure = 'maps_table'").fetchone()[0]
    assert rows == 8  # vets is mapped twice

def test_the_one_shared_table_links_the_two_services(tables_db):
    shared = tables_db.execute(
        "SELECT a.src_node, b.src_node, a.dst_node FROM edge_fact a "
        "JOIN edge_fact b on b.dst_node = a.dst_node AND a.src_node < b.src_node "
        "WHERE a.measure = 'maps_table' AND b.measure = 'maps_table'").fetchall()
    assert [(short(a), short(b), t) for a, b, t in shared] == [("vet.Vet", "vets.model.Vet", "table:vets")]

@pytest.fixture
def persists_db(db):
    load_persists(db, FACTS)
    return db

def persist_pairs(db, measure):
    """Class-level (source, entity) -> value for one persist measure, short names."""
    return {(short(s), short(d)): v for s, d, v in db.execute(
        "SELECT s.parent_class, e.dst_node, SUM(e.value) FROM edge_fact e "
        "JOIN node s ON s.node_id = e.src_node WHERE e.measure = ? "
        "GROUP BY s.parent_class, e.dst_node", (measure,))}

def test_reads(persists_db):
    assert set(persist_pairs(persists_db, "persist_read")) == {
        ("owner.OwnerRepository", "owner.Owner"),           # findById, findByLastNameStartingWith
        ("owner.OwnerRepository", "owner.PetType"),         # findPetTypes
        ("owner.OwnerRepository", "owner.Visit"),           # findVisitsByOwnerId (modification B)
        ("owner.OwnerRepository", "vet.Vet"),               # findVets (modification A)
        ("vets.model.VetRepository", "vets.model.Vet"),     # inherited findAll 
    }

def test_writes_cascade_from_owner_to_pets_and_visits(persists_db): 
    assert persist_pairs(persists_db, "persist_write") == {
        ("owner.OwnerRepository", "owner.Owner"): 5,        # five inherited save(owner) calls
        ("owner.OwnerRepository", "owner.Pet"): 5,          # cascade = ALL
        ("owner.OwnerRepository", "owner.Visit"): 5,        # cascade = ALL, through Pet 
    }

@pytest.fixture
def endpoints_db(db):
    load_calls(db, FACTS)
    for load in (load_types, load_tables, load_persists, load_endpoints):
        load(db, FACTS)
    return db

def reached_classes(db, endpoint):
    """Short names of the classes an endpoint reaches."""
    return {short(n) for n, in db.execute(
        "SELECT node_id FROM endpoint_reach WHERE endpoint = ? AND unit_level = 'class'", (endpoint,))}

def test_sixteen_endpoints(endpoints_db):
    names = {n for n, in endpoints_db.execute("SELECT name FROM node WHERE node_type = 'endpoint'")}
    assert names == {   # as listed in clinic-core's MODIFICATIONS.md, plus GET /vets
        "GET /", "GET /oups", "GET /owners/new", "POST /owners/new", "GET /owners/find", "GET /owners",
        "GET /owners/{ownerId}", "GET /owners/{ownerId}/edit", "POST /owners/{ownerId}/edit",
        "GET /owners/{ownerId}/pets/new", "POST /owners/{ownerId}/pets/new",
        "GET /owners/{ownerId}/pets/{petId}/edit", "POST /owners/{ownerId}/pets/{petId}/edit",
        "GET /owners/{ownerId}/pets/{petId}/visits/new", "POST /owners/{ownerId}/pets/{petId}/visits/new",
        "GET /vets",
    }

def test_each_endpoint_starts_at_its_controller(endpoints_db):
    at_zero = endpoints_db.execute(
        "SELECT COUNT(*) FROM endpoint_reach r JOIN node e ON e.node_id = r.endpoint "
        "WHERE r.unit_level = 'class' AND r.node_id = e.parent_class AND r.hops = 0").fetchone()[0]
    assert at_zero == 16

def test_controller_hooks_run_before_every_handler(endpoints_db):
    # populateVets (@ModelAttribute) reads the vets for the new-visit form: modification A
    assert "vet.Vet" in reached_classes(endpoints_db, "endpoint:clinic-core:GET /owners/{ownerId}/pets/{petId}/visits/new")
    # findOwner (@ModelAttribute) runs even for the new-owner form
    assert "owner.OwnerRepository" in reached_classes(endpoints_db, "endpoint:clinic-core:GET /owners/new")

def test_vets_endpoint_stays_in_vets(endpoints_db):
    assert reached_classes(endpoints_db, "endpoint:vets:GET /vets") == {
        "vets.web.VetResource", "vets.model.VetRepository", "vets.model.Vet", 
        "vets.model.Specialty"}         # loaded eagerly with each Vet

def test_every_class_is_reached(endpoints_db):
    unreached = {n for n, in endpoints_db.execute(
        "SELECT name FROM node WHERE node_type IN ('class', 'entity') "
        "AND node_id NOT IN (SELECT node_id FROM endpoint_reach WHERE unit_level = 'class')")}
    assert unreached == set()

def test_framework_called_classes_are_reached(endpoints_db):
    pet_form = reached_classes(endpoints_db, "endpoint:clinic-core:POST /owners/{ownerId}/pets/new")
    assert "owner.PetValidator" in pet_form       # created in the initPetBinder hook
    assert "owner.PetTypeFormatter" in pet_form   # Formatter<PetType>, called by Spring

# --- DECISIONS 25: a call through an interface, on made-up facts in the shape of Cargo Tracking's
#   BookingService (interface) <- BookingServiceImpl; CargoRepository <- CargoRepositoryJPA,
#   whose default store() calls Spring Data's save.

def made_up_class(name, kind="class", interfaces=(), methods=(), annotations=(), service="core", superclass=None):
    return {"name": name, "service": service, "kind": kind, "superclass": superclass,
            "interfaces": list(interfaces), "signature_types": [],
            "annotations": [{"type": a, "values": ""} for a in annotations], "fields": [],
            "methods": [{"id": f"{name}::{m}()", "name": m, "parameters": [], "annotations": [],
                         "flags": flags, "calls": [list(c) for c in calls], "types": []}
                        for m, flags, calls in methods]}

ABSTRACT = ["ACC_PUBLIC", "ACC_ABSTRACT"]
INTERFACE_FACTS = [
    made_up_class("a.Controller", methods=[("book", [], [("a.BookingService", "book", [], "invokeinterface")])]),
    made_up_class("a.BookingService", "interface", methods=[("book", ABSTRACT, [])]),
    made_up_class("a.BookingServiceImpl", interfaces=["a.BookingService"],
                  methods=[("book", [], [("a.CargoRepository", "store", [], "invokeinterface")])]),
    made_up_class("a.CargoRepository", "interface", methods=[("store", ABSTRACT, [])]),
    made_up_class("a.CargoRepositoryJPA", "interface",
                  interfaces=["a.CargoRepository", "org.springframework.data.jpa.repository.JpaRepository"],
                  methods=[("store", ["ACC_PUBLIC"], [("a.CargoRepositoryJPA", "save", [], "invokeinterface")])]),
    made_up_class("a.Config", annotations=["org.springframework.context.annotation.Configuration"]),
]

def test_an_interface_call_also_reaches_its_implementations():
    con = connect(":memory:")
    load_nodes(con, INTERFACE_FACTS)
    load_calls(con, INTERFACE_FACTS)
    calls = {(s.removeprefix("a."), d.removeprefix("a.")) for s, d in con.execute(
        "SELECT src_node, dst_node FROM edge_fact WHERE edge_type = 'calls'")}
    assert calls == {
        ("Controller::book()", "BookingService::book()"),
        ("Controller::book()", "BookingServiceImpl::book()"),           # the implementation
        ("BookingServiceImpl::book()", "CargoRepository::store()"),
        ("BookingServiceImpl::book()", "CargoRepositoryJPA::store()"),  # a default method
        ("CargoRepositoryJPA::store()", "CargoRepositoryJPA"),          # Spring Data's save
    }
    assert "a.Config" not in {n for n, in con.execute("SELECT node_id FROM node")}


# --- DECISIONS 53: a contract compiled into two services, in the shape of Cargo Tracking's split:
#   com.pathfinder.api.GraphTraversalService is in both; cargo implements it with an HTTP client,
#   pathfinder with the real search.

def find(owner):
    return [("find", [], [(owner, "find", [], "invokeinterface")])]

SPLIT_FACTS = [
    made_up_class("p.api.Search", "interface", methods=[("find", ABSTRACT, [])], service="cargo"),
    made_up_class("p.api.Search", "interface", methods=[("find", ABSTRACT, [])], service="pathfinder"),
    made_up_class("p.internal.SearchImpl", interfaces=["p.api.Search"], methods=[("find", [], [])], service="pathfinder"),
    made_up_class("p.web.Controller", methods=find("p.api.Search"), service="pathfinder"),
    made_up_class("c.routing.Client", interfaces=["p.api.Search"], methods=[("find", [], [])], service="cargo"),
    made_up_class("c.routing.Router", methods=find("p.api.Search"), service="cargo"),
]

def test_a_class_in_two_services_is_one_shared_node_placed_by_its_package():
    con = connect(":memory:")
    load_nodes(con, SPLIT_FACTS)
    assert con.execute("SELECT parent_service FROM node WHERE node_id = 'p.api.Search'").fetchall() == [
        ("service:pathfinder",)]
    assert con.execute("SELECT target_id, label FROM annotation WHERE kind = 'shared'").fetchall() == [
        ("p.api.Search", "cargo, pathfinder")]

def test_an_interface_call_reaches_only_implementations_in_the_callers_service():
    con = connect(":memory:")
    load_nodes(con, SPLIT_FACTS)
    load_calls(con, SPLIT_FACTS)
    calls = set(con.execute("SELECT src_node, dst_node FROM edge_fact WHERE edge_type = 'calls'"))
    assert calls == {
        ("c.routing.Router::find()", "p.api.Search::find()"),
        ("c.routing.Router::find()", "c.routing.Client::find()"),       # not pathfinder's SearchImpl
        ("p.web.Controller::find()", "p.api.Search::find()"),
        ("p.web.Controller::find()", "p.internal.SearchImpl::find()"),
    }


# --- DECISIONS 52: data objects, built in and marked by the project

def test_data_kinds():
    classes = {c["name"]: c for c in [
        made_up_class("d.Money", annotations=["jakarta.persistence.Embeddable"]),
        made_up_class("d.Status", superclass="java.lang.Enum"),
        made_up_class("d.Point", superclass="java.lang.Record"),
        made_up_class("d.Base", interfaces=["shared.ValueObject"]),         # the project's marker
        made_up_class("d.TrackingId", superclass="d.Base"),                 # marked through its superclass
        made_up_class("d.Event", annotations=["shared.Data"]),              # a marker annotation
        made_up_class("d.Service"),
    ]}
    markers = {"shared.ValueObject", "shared.Data"}
    assert {n: data_kind(c, classes, markers) for n, c in classes.items()} == {
        "d.Money": "embeddable", "d.Status": "enum", "d.Point": "record", "d.Base": "marked",
        "d.TrackingId": "marked", "d.Event": "marked", "d.Service": None}
    assert data_kind(classes["d.TrackingId"], classes) is None              # no markers given
