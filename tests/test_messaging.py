"""Queues read from the spring-patterns fixture: each way of sending and listening with JMS,
Kafka and RabbitMQ, and what is reported when a destination cannot be placed (DECISIONS 49)."""
from pathlib import Path

import pytest

from loader import load_static
from loader.db import connect
from loader.extract_bytecode import extract
from loader.messaging import load_messaging, topic_match

FIXTURE = Path(__file__).resolve().parent / "fixtures" / "spring-patterns"
O, S = "demo.orders.", "demo.shipping."


@pytest.fixture(scope="module")
def loaded():
    facts = extract(FIXTURE)["classes"]
    con = connect(":memory:")
    load_static.load_nodes(con, facts)
    load_static.load_calls(con, facts)
    report = load_messaging(con, facts)
    yield con, report
    con.close()


def edges(con, edge_type, measure):
    return {(s, d) for s, d in con.execute(
        "SELECT src_node, dst_node FROM edge_fact WHERE edge_type = ? AND measure = ?", (edge_type, measure))}


def via_queue(con, sender, listener):
    return (sender, listener) in edges(con, "calls", "via_queue")


def test_jms_queue_bean_wired_by_qualifier_reaches_the_listener_attached_by_hand(loaded):
    # field -> constructor parameter -> @Qualifier("ordersQueue") -> createQueue("OrdersQueue")
    con, _ = loaded
    assert (O + "OrderEvents::placed(demo.orders.Order)", "queue:OrdersQueue") in edges(con, "publishes", "sends")
    assert (O + "OrdersListener::onMessage(jakarta.jms.Message)", "queue:OrdersQueue") in edges(con, "subscribes", "consumes")


def test_jms_send_by_name_and_kafka_across_services(loaded):
    con, _ = loaded
    assert via_queue(con, O + "OrderEvents::audited(java.lang.String)", O + "AuditListener::on(java.lang.String)")
    assert via_queue(con, O + "OrderEvents::paid(java.lang.String)", "demo.payments.PaymentListener::on(java.lang.String)")


def test_rabbit_default_direct_and_topic_exchanges(loaded):
    con, _ = loaded
    send = lambda m: O + f"ShippingEvents::{m}(java.lang.String)"
    assert via_queue(con, send("shipped"), S + "ShipmentListener::on(java.lang.String)")        # default exchange
    assert via_queue(con, send("label"), S + "LabelListener::on(java.lang.String)")             # direct, #{labelsQueue.name}
    assert via_queue(con, send("placed"), S + "AuditEventsListener::handle(java.lang.String)")  # topic order.*, @RabbitHandler


def test_rabbit_fanout_reaches_both_bound_queues(loaded):
    # b1 bound on @QueueBinding; b2 bound by a bean and read by a container with an adapter
    con, _ = loaded
    send = O + "ShippingEvents::broadcast(java.lang.String)"
    assert via_queue(con, send, S + "BroadcastListener::on(java.lang.String)")
    assert via_queue(con, send, S + "Receiver::receive(java.lang.String)")


def test_only_queues_in_use_become_nodes(loaded):
    con, _ = loaded
    queues = {n for n, in con.execute("SELECT name FROM node WHERE node_type = 'queue'")}
    assert queues == {"OrdersQueue", "AuditQueue", "payments", "shipments", "labels", "audit-events", "b1", "b2"}


def test_what_cannot_be_placed_is_reported(loaded):
    _, report = loaded
    assert report == {"send not placed on a queue: OrderEvents.regional (destination)": 1,
                      "send not placed on a queue: ShippingEvents.invoiced (exchange events, key invoice.created)": 1}


def test_topic_patterns():
    assert topic_match("order.*", "order.placed") and not topic_match("order.*", "order.a.b")
    assert topic_match("order.#", "order") and topic_match("order.#", "order.a.b") and topic_match("#", "a.b")
    assert not topic_match("order.*", "invoice.created")
