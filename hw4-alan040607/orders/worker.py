from common.broker import REQUESTS, RESULTS, run_worker
from common.models import PaymentResult


def apply_result(db, body: bytes):
    event = PaymentResult.model_validate_json(body)
    status = "FINISHED" if event.result == "SUCCESS" else "CANCELLED"
    # Повторный ответ не может изменить уже завершённый заказ.
    db.execute(
        "UPDATE orders SET status = %s WHERE id = %s AND status = 'NEW'",
        (status, event.order_id),
    )


if __name__ == "__main__":
    run_worker(RESULTS, REQUESTS, apply_result)
