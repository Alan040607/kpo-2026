import json
from uuid import uuid4

import pytest
from pika.exceptions import UnroutableError

from common.broker import REQUESTS, open_channel, publish, rabbit_connection, send_one
from common.models import PaymentRequested, PaymentResult
from orders import api
from orders.worker import apply_result
from payments import worker
from tests.helpers import balance, final_status, fund, order, wait_for


@pytest.mark.parametrize("initial, expected", [(100000, "FINISHED"), (100, "CANCELLED")])
def test_redelivery(client, orders_db, payments_db, initial, expected):
    fund(client, initial)
    oid = order(client, 30000)
    assert final_status(client, oid) == expected
    if expected == "CANCELLED":
        # Даже после пополнения старый отказ нельзя превратить в оплату.
        client.post("/accounts/top-up", json={"amount": 100000}).raise_for_status()
    before = balance(client)
    original = orders_db.execute(
        "SELECT payload FROM outbox WHERE order_id = %s", (oid,)
    ).fetchone()
    payload = original["payload"]
    duplicate_id = uuid4()
    with rabbit_connection() as rabbit:
        channel = open_channel(rabbit)
        publish(channel, REQUESTS, payload)
        publish(channel, REQUESTS, {**payload, "event_id": str(duplicate_id)})

    def processed():
        return payments_db.execute(
            "SELECT 1 FROM inbox WHERE event_id = %s AND processed_at IS NOT NULL", (duplicate_id,)
        ).fetchone()

    wait_for(processed)
    assert balance(client) == before
    assert final_status(client, oid) == expected
    for table, count in [("payments", 1), ("inbox", 2), ("outbox", 1)]:
        row = payments_db.execute(
            f"SELECT count(*) AS n FROM {table} WHERE order_id = %s", (oid,)
        ).fetchone()
        assert row["n"] == count


def test_repeated_result(client, orders_db):
    fund(client, 500)
    oid = order(client, 300)
    assert final_status(client, oid) == "FINISHED"
    for result in ("SUCCESS", "INSUFFICIENT_FUNDS"):
        event = PaymentResult(event_id=uuid4(), order_id=oid, result=result)
        apply_result(orders_db, event.model_dump_json().encode())
    assert final_status(client, oid) == "FINISHED"
    assert balance(client) == 200


def fail_to_save(db, event):
    raise RuntimeError("Имитируем сбой Outbox")


def test_order_rollback(orders_db, monkeypatch):
    monkeypatch.setattr(api, "save_event", fail_to_save)
    uid = uuid4().int % 10**15 + 1
    with pytest.raises(RuntimeError, match="Outbox"), orders_db.transaction():
        api.insert_order(orders_db, uid, api.NewOrder(amount=50, description="Книга"))
    assert orders_db.execute("SELECT 1 FROM orders WHERE user_id = %s", (uid,)).fetchone() is None


def test_payment_rollback_and_retry(payments_db, monkeypatch):
    # Временные таблицы видны только этому соединению. Фоновый worker не заберёт задачу.
    db = payments_db
    for table in ("accounts", "inbox", "payments", "outbox"):
        db.execute(f"CREATE TEMP TABLE {table} (LIKE public.{table} INCLUDING ALL)")
    db.execute("INSERT INTO accounts (user_id, balance) VALUES (42, 1000)")
    event = PaymentRequested(event_id=uuid4(), user_id=42, order_id=uuid4(), amount=700)
    body = event.model_dump_json().encode()
    worker.store_request(db, body)
    worker.store_request(db, body)
    assert db.execute("SELECT count(*) AS n FROM inbox").fetchone()["n"] == 1

    with monkeypatch.context() as patch:
        patch.setattr(worker, "save_event", fail_to_save)
        with pytest.raises(RuntimeError, match="Outbox"):
            worker.process_one(db)

    assert db.execute("SELECT balance FROM accounts").fetchone()["balance"] == 1000
    assert db.execute("SELECT processed_at FROM inbox").fetchone()["processed_at"] is None
    assert db.execute("SELECT 1 FROM payments").fetchone() is None
    assert worker.process_one(db)
    assert not worker.process_one(db)
    assert db.execute("SELECT balance FROM accounts").fetchone()["balance"] == 300
    assert db.execute("SELECT payload FROM outbox").fetchone()["payload"]["result"] == "SUCCESS"


def test_unsent_event_survives_routing_error(orders_db):
    # Изолируем тест от настоящего orders-worker и используем отдельную очередь.
    db = orders_db
    db.execute("CREATE TEMP TABLE outbox (LIKE public.outbox INCLUDING ALL)")
    db.execute("CREATE TEMP TABLE orders (LIKE public.orders INCLUDING ALL)")
    order_data = api.insert_order(db, 42, api.NewOrder(amount=700, description="Книга"))
    queue = f"test.{uuid4()}"
    with rabbit_connection() as rabbit:
        channel = open_channel(rabbit)
        with pytest.raises(UnroutableError):
            send_one(db, channel, queue)
        row = db.execute("SELECT event_id, sent_at FROM outbox").fetchone()
        assert row["sent_at"] is None

        channel.queue_declare(queue=queue, exclusive=True)
        assert send_one(db, channel, queue)
        assert not send_one(db, channel, queue)
        message, properties, body = channel.basic_get(queue=queue, auto_ack=False)
        assert properties.message_id == str(row["event_id"])
        assert json.loads(body)["order_id"] == str(order_data.id)
        channel.basic_ack(message.delivery_tag)
        assert db.execute("SELECT sent_at FROM outbox").fetchone()["sent_at"] is not None
