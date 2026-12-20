"""Повторно отправить запрос оплаты существующего заказа для демонстрации."""

import os
import sys
from uuid import UUID, uuid4

import psycopg

from common.broker import REQUESTS, open_channel, publish, rabbit_connection


def replay(order_id: UUID):
    with psycopg.connect(os.environ["ORDERS_DB"]) as db:
        row = db.execute("SELECT payload FROM outbox WHERE order_id = %s", (order_id,)).fetchone()
    if not row:
        raise SystemExit("Заказ не найден")
    payload = row[0]
    with rabbit_connection() as rabbit:
        channel = open_channel(rabbit)
        publish(channel, REQUESTS, payload)
        publish(channel, REQUESTS, {**payload, "event_id": str(uuid4())})
    print(f"Для заказа {order_id} отправлены исходное событие и копия с новым event_id")


if __name__ == "__main__":
    replay(UUID(sys.argv[1]))
