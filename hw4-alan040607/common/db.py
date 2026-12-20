import os

import psycopg
from psycopg.rows import dict_row
from psycopg.types.json import Jsonb

from common.models import PaymentRequested, PaymentResult


def connect():
    return psycopg.connect(os.environ["DATABASE_URL"], row_factory=dict_row, connect_timeout=5)


def save_event(db, event: PaymentRequested | PaymentResult):
    # Используем соединение вызывающего кода, чтобы событие попало в ту же транзакцию.
    db.execute(
        "INSERT INTO outbox (event_id, order_id, payload) VALUES (%s, %s, %s)",
        (event.event_id, event.order_id, Jsonb(event.model_dump(mode="json"))),
    )


def health():
    with connect() as db:
        db.execute("SELECT 1 FROM outbox LIMIT 1")
    return {"status": "ok"}
