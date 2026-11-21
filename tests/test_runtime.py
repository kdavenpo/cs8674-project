from pathlib import Path

import pytest

from analysis.cluster import cluster_all
from analysis.metrics import score_all
from analysis.runtime import calls_by_endpoint, estimate_all, estimate_latency, estimated_p95, remote_calls
from loader.db import connect
from loader.load_dynamic import load_run
from loader.load_static import (
    analyzed, load_calls, load_endpoints, load_http, load_messaging, load_nodes, load_persists, load_stateless,
    load_tables, load_types, read_facts,
)

DATA = Path(__file__).resolve().parent.parent / "data"
FACTS = read_facts(DATA / "static" / "2026-11-07" / "facts.json")
RUN = DATA / "dynamic" / "2026-10-25-run1"
E = "endpoint:clinic-core:"

def test_remote_calls_by_hand():
    calls = [("e", "a"), ("a", "b"), ("b", "c")]
    assert remote_calls({"e": 0, "a": 0, "b": 1, "c": 1}, calls) == 1     # only a -> b crosses
    assert remote_calls({"e": 0, "a": 1, "b": 2, "c": 2}, calls) == 2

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
    # the same again for the calls behind a queue (DECISIONS 59), all zero in the pilot
    assert db.execute("SELECT COUNT(*) FROM metric_result").fetchone()[0] == 51 + 51 + 28

def test_estimated_p95_by_hand():
    # two endpoints: 3 requests at 10 ms with no remote calls, 1 request at 20 ms with 2
    load, p95, remote = {"a": 3, "b": 1}, {"a": 10.0, "b": 20.0}, {"a": 0, "b": 2}
    assert estimated_p95(load, p95, remote, 0.5) == pytest.approx((3 * 10 + 1 * (20 + 2 * 0.5)) / 4)

def test_estimated_p95_adds_only_calls_beyond_the_starting_system():
    # the measured p95 already includes the starting system's own remote calls (DECISIONS 61):
    # b's one call in C0 is in its 20 ms, so a decomposition with 3 adds 2, and one with none saves 1
    load, p95, c0 = {"a": 3, "b": 1}, {"a": 10.0, "b": 20.0}, {"a": 0, "b": 1}
    assert estimated_p95(load, p95, c0, 0.5, c0) == pytest.approx((3 * 10 + 20) / 4)
    assert estimated_p95(load, p95, {"a": 0, "b": 3}, 0.5, c0) == pytest.approx((3 * 10 + 21) / 4)
    assert estimated_p95(load, p95, {"a": 0, "b": 0}, 0.5, c0) == pytest.approx((3 * 10 + 19.5) / 4)

def test_latency_estimates_saved(db, estimated):
    estimate = estimate_latency(db, RUN.name, 1.0)
    # C0 makes no remote calls, so its estimate is the measured baseline (about 61 ms)
    assert estimate["C0"] == pytest.approx(60.9, abs=0.1)
    assert estimate["C2"] > estimate["C1"] > estimate["C0"]
    count = "SELECT COUNT(*) FROM metric_result WHERE metric = 'estimated_p95_ms'"
    assert db.execute(count).fetchone()[0] == 3


@pytest.fixture(scope="module")
def cargo():
    """Cargo Tracking's static data, loaded as load_static does."""
    facts = read_facts(DATA / "static" / "2026-11-15" / "facts.json")
    con = connect(":memory:")
    load_nodes(con, facts)
    load_calls(con, facts)
    load_messaging(con, facts)
    load_http(con, facts, analyzed(facts))
    for load in (load_types, load_tables, load_persists, load_endpoints, load_stateless):
        load(con, facts)
    yield con
    con.close()


def test_a_call_through_an_interface_counts_once(cargo):
    # Cargo's booking facade calls CargoRepository.find; it runs CargoRepositoryJPA.find. One call,
    # counted at the implementation, not also at the interface (DECISIONS 58).
    con = cargo
    facade = "se.citerus.dddsample.interfaces.booking.facade.internal.BookingServiceFacadeImpl"
    called = {b for a, b in calls_by_endpoint(con)["endpoint:cargo-core:ANY /admin/selectItinerary"] if a == facade}
    assert "se.citerus.dddsample.infrastructure.persistence.jpa.CargoRepositoryJPA" in called
    assert "se.citerus.dddsample.domain.model.cargo.CargoRepository" not in called


def test_calls_behind_a_queue_are_kept_apart(cargo):
    # POST /handlingReport hands the report to the message sender, which queues it; the handling
    # service records the event after the response (DECISIONS 59).
    report = "endpoint:cargo-core:POST /handlingReport"
    service = "se.citerus.dddsample.application.impl.HandlingEventServiceImpl"
    sender = "se.citerus.dddsample.infrastructure.messaging.jms.JmsApplicationEventsImpl"
    during = {b for _, b in calls_by_endpoint(cargo)[report]}
    behind = {a for a, _ in calls_by_endpoint(cargo, background=True)[report]}
    assert sender in during and service not in during
    assert service in behind


def test_the_pilot_has_nothing_behind_a_queue(db):
    assert db.execute("SELECT COUNT(*) FROM endpoint_reach WHERE background = 1").fetchone()[0] == 0


def test_stateless_classes(cargo):
    # DTOs, assemblers and parsers ship in every service; services, factories that use a
    # repository, repositories and queue listeners do not (DECISIONS 60).
    found = {n.rsplit(".", 1)[-1] for n, in cargo.execute("SELECT target_id FROM annotation WHERE kind = 'stateless'")}
    assert {"CargoRoutingDTO", "CargoRoutingDTOAssembler", "HandlingReportParser", "TrackCommandValidator"} <= found
    assert not {"BookingServiceImpl", "CargoFactory", "CargoRepositoryJPA", "ItineraryCandidateDTOAssembler",
                "SimpleLoggingConsumer", "PathfinderClient"} & found


def test_the_service_view_lists_an_interface_call_once(cargo):
    # as in the remote-call count, a call through an interface is listed at its implementation
    # only, so a build specification does not ask for the same call twice (DECISIONS 62)
    from analysis.service_view import crossing_calls
    every = {n: i for i, (n,) in enumerate(cargo.execute(
        "SELECT node_id FROM node WHERE node_type IN ('class', 'entity', 'endpoint')"))}
    listed = {(a, b) for *_, a, b, _ in crossing_calls(cargo, every)}
    facade = "se.citerus.dddsample.interfaces.booking.facade.internal.BookingServiceFacadeImpl"
    called = {b.partition("::")[0] for a, b in listed if a.startswith(facade + "::")}
    assert "se.citerus.dddsample.infrastructure.persistence.jpa.CargoRepositoryJPA" in called
    assert "se.citerus.dddsample.domain.model.cargo.CargoRepository" not in called
