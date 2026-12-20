import logging
from uuid import uuid4

from common.broker import REQUESTS, RESULTS, run_worker
from common.db import save_event
from common.models import PaymentRequested, PaymentResult

logger = logging.getLogger(__name__)


def store_request(db, body: bytes):
    event = PaymentRequested.model_validate_json(body)
    db.execute(
        """INSERT INTO inbox (event_id, order_id, user_id, amount)
           VALUES (%s, %s, %s, %s) ON CONFLICT (event_id) DO NOTHING""",
        (event.event_id, event.order_id, event.user_id, event.amount),
    )


def charge(db, user_id, amount):
    # Проверка остатка и списание выполняются одной командой.
    updated = db.execute(
        """UPDATE accounts SET balance = balance - %s
           WHERE user_id = %s AND balance >= %s RETURNING balance""",
        (amount, user_id, amount),
    ).fetchone()
    if updated is not None:
        return "SUCCESS"
    account = db.execute("SELECT 1 FROM accounts WHERE user_id = %s", (user_id,)).fetchone()
    return "NO_ACCOUNT" if account is None else "INSUFFICIENT_FUNDS"


def process_one(db):
    with db.transaction():
        task = db.execute(
            """SELECT event_id, order_id, user_id, amount FROM inbox
               WHERE processed_at IS NULL ORDER BY received_at
               LIMIT 1 FOR UPDATE SKIP LOCKED"""
        ).fetchone()
        if task is None:
            return False

        # Сначала занимаем уникальный order_id. Только победитель меняет баланс.
        order_id = task["order_id"]
        inserted = db.execute(
            """INSERT INTO payments (order_id, user_id, amount, result)
               VALUES (%s, %s, %s, 'PENDING')
               ON CONFLICT (order_id) DO NOTHING RETURNING order_id""",
            (order_id, task["user_id"], task["amount"]),
        ).fetchone()
        if inserted:
            result = charge(db, task["user_id"], task["amount"])
            db.execute("UPDATE payments SET result = %s WHERE order_id = %s", (result, order_id))
            save_event(db, PaymentResult(event_id=uuid4(), order_id=order_id, result=result))
            logger.info("Заказ %s, результат %s", order_id, result)
        else:
            logger.info("Повтор заказа %s пропущен", order_id)

        db.execute("UPDATE inbox SET processed_at = now() WHERE event_id = %s", (task["event_id"],))
        return True


if __name__ == "__main__":
    run_worker(REQUESTS, RESULTS, store_request, process_one)
