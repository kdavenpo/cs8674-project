from pathlib import Path

import pytest 

from loader.db import connect 
from loader.load_static import (
    load_calls, load_endpoints, load_nodes, load_persists, load_tables, load_types, source_path,
)

SNAPSHOT = Path(__file__).resolve().parent.parent / "data" / "static" / "2026-10-18"
BYTECODE = Path(__file__).resolve().parent.parent / "data" / "bytecode" / "2026-10-25"

@pytest.fixture
def db():
    con = connect(":memory:")
    load_nodes(con, SNAPSHOT)
    yield con 
    con.close() 

def count(db, node_type):
    return db.execute("SELECT COUNT(*) FROM node WHERE node_type = ?", (node_type,)).fetchone()[0]

def test_node_counts(db):
    assert count(db, "service") == 2
    assert count(db, "class") + count(db, "entity") == 20   #26 analyzed minus 6 excluded
    assert count(db, "entity") == 7
    assert count(db, "method") == 127

def test_excluded_classes_are_the_memos_six(db):
    # with test_node_counts (20 of 26 kept), this shows the rule excludes exactly these six
    memo_5_2 = {"PetClinicApplication", "PetClinicRuntimeHints", "CacheConfiguration",
                "WebConfiguration", "VetsServiceApplication", "CacheConfig"}
    names = {row[0] for row in db.execute("SELECT name FROM node")}
    assert not names & memo_5_2

def test_each_service_has_its_own_vet_entity(db):
    rows = db.execute(
        "SELECT parent_service FROM node WHERE name = 'Vet' AND node_type = 'entity' ORDER BY 1"
    ).fetchall()
    assert rows == [("service:clinic-core",), ("service:vets",)]

@pytest.fixture
def calls_db(db):
    load_calls(db, SNAPSHOT, BYTECODE)   
    return db 

def short(name):
    return name.removeprefix("org.springframework.samples.petclinic.")

def test_call_counts(calls_db):
    rows = {provenance: (n, total) for provenance, n, total in calls_db.execute(
        "SELECT provenance, COUNT(*), SUM(value) FROM edge_fact WHERE edge_type = 'calls' GROUP BY provenance")} 
    assert rows["analyzer"] == (43, 46)
    assert rows["memo 9: receiver from bytecode"] == (28, 32)   # same 78 call sites as the analyzer found
    assert rows["memo 5.3: inherited Spring Data call"] == (6, 6)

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
    load_types(db, SNAPSHOT)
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
    load_tables(db, SNAPSHOT)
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
    load_persists(db, SNAPSHOT)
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
    load_calls(db, SNAPSHOT, BYTECODE)
    for load in (load_types, load_tables, load_persists, load_endpoints):
        load(db, SNAPSHOT)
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

def test_service_folder_from_windows_or_posix_paths():
    expected = ("billing", "billing/src/main/java/a/B.java")
    assert source_path(r"C:\work\apps\billing\src\main\java\a\B.java") == expected
    assert source_path("/home/me/apps/billing/src/main/java/a/B.java") == expected   
