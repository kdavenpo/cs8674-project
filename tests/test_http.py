"""Request mappings and HTTP calls between services, read from the spring-patterns fixture
(loader.mappings, DECISIONS 50; loader.http, DECISIONS 51)."""
from pathlib import Path

import pytest

from loader import load_static
from loader.db import connect
from loader.extract_bytecode import extract
from loader.mappings import handlers, join, template_fits

FIXTURE = Path(__file__).resolve().parent / "fixtures" / "spring-patterns"


@pytest.fixture(scope="module")
def facts():
    return extract(FIXTURE)["classes"]


@pytest.fixture(scope="module")
def loaded(facts):
    con = connect(":memory:")
    load_static.load_nodes(con, facts)
    load_static.load_calls(con, facts)
    report = load_static.load_http(con, facts, load_static.analyzed(facts))
    yield con, report
    con.close()


def test_mappings_with_a_prefix_a_method_no_method_and_two_paths(facts):
    found = {(verb, path) for verb, path, _ in handlers(load_static.analyzed(facts))}
    assert {("POST", "/orders/place"), ("ANY", "/orders/list"), ("GET", "/orders/a"), ("GET", "/orders/b"),
            ("GET", "/payments/status"), ("GET", "/payments/fee/{id}")} == found


def test_paths_and_templates():
    assert join("/admin", "list") == "/admin/list" and join("", "") == "/"
    assert template_fits("/payments/fee/{id}", "/payments/fee/42")
    assert template_fits("/payments/fee/{id}", "/payments/fee/{feeId}")
    assert not template_fits("/payments/fee/{id}", "/payments/fee")


def test_client_calls_reach_the_other_services_handlers(loaded):
    # RestClient with the path in a lambda; RestTemplate with a full URL
    con, report = loaded
    edges = {(s, d) for s, d in con.execute("SELECT src_node, dst_node FROM edge_fact WHERE measure = 'via_http'")}
    assert edges == {("demo.orders.PaymentsClient::status(java.lang.String)", "demo.payments.PaymentController::status()"),
                     ("demo.orders.PaymentsClient::fee(java.lang.String)", "demo.payments.PaymentController::fee()")}
    assert not report
