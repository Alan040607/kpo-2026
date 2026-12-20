import json
import logging
import os
import time

import pika
import psycopg
from pydantic import ValidationError

from common.db import connect

logger = logging.getLogger(__name__)

REQUESTS = "payment.requested"
RESULTS = "payment.result"


def rabbit_connection():
    params = pika.URLParameters(os.environ["AMQP_URL"])
    params.blocked_connection_timeout = 10
    return pika.BlockingConnection(params)


def open_channel(connection):
    channel = connection.channel()
    for queue in (REQUESTS, RESULTS):
        channel.queue_declare(queue=queue, durable=True)
    channel.confirm_delivery()
    return channel


def publish(channel, queue, payload):
    channel.basic_publish(
        exchange="",
        routing_key=queue,
        body=json.dumps(payload).encode(),
        properties=pika.BasicProperties(
            message_id=payload["event_id"], delivery_mode=2, content_type="application/json"
        ),
        mandatory=True,
    )


def send_one(db, channel, queue):
    with db.transaction():
        row = db.execute(
            """SELECT event_id, payload FROM outbox WHERE sent_at IS NULL
               ORDER BY created_at LIMIT 1 FOR UPDATE SKIP LOCKED"""
        ).fetchone()
        if row is None:
            return False
        # В режиме confirm_delivery Pika дождётся подтверждения или бросит исключение.
        publish(channel, queue, row["payload"])
        db.execute("UPDATE outbox SET sent_at = now() WHERE event_id = %s", (row["event_id"],))
        logger.info("Отправлено в %s, заказ %s", queue, row["payload"]["order_id"])
        return True


def receive_one(db, channel, queue, handle):
    message, _, body = channel.basic_get(queue=queue, auto_ack=False)
    if message is None:
        return False
    try:
        with db.transaction():
            handle(db, body)
    except ValidationError:
        logger.exception("Некорректное сообщение в %s", queue)
        channel.basic_reject(message.delivery_tag, requeue=False)
        return True
    # Если процесс упал между COMMIT и ACK, RabbitMQ доставит сообщение снова.
    channel.basic_ack(message.delivery_tag)
    return True


def run_worker(incoming, outgoing, handle, process_inbox=None):
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    logging.getLogger("pika").setLevel(logging.WARNING)
    while True:
        try:
            with connect() as db, rabbit_connection() as rabbit:
                channel = open_channel(rabbit)
                logger.info("Обработчик %s готов", incoming)
                while True:
                    received = receive_one(db, channel, incoming, handle)
                    processed = process_inbox(db) if process_inbox else False
                    sent = send_one(db, channel, outgoing)
                    if not (received or processed or sent):
                        rabbit.sleep(0.2)
        except (pika.exceptions.AMQPError, psycopg.Error, OSError):
            logger.exception("Ошибка соединения или транзакции. Повтор через 2 секунды")
            time.sleep(2)
