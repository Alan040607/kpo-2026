import os
from concurrent.futures import ThreadPoolExecutor
from threading import Barrier

import psycopg

from payments.worker import charge
from tests.helpers import balance, fund


def test_two_connections_charge_same_account(client):
    """Проверяем гонку даже при запуске всего одного payments-worker."""
    fund(client, 100000)
    uid = int(client.headers["X-User-Id"])
    ready = Barrier(2, timeout=10)

    def pay():
        with psycopg.connect(os.environ["PAYMENTS_DB"]) as db:
            ready.wait()
            return charge(db, uid, 80000)

    with ThreadPoolExecutor(max_workers=2) as pool:
        tasks = [pool.submit(pay) for _ in range(2)]
        results = [task.result() for task in tasks]
    assert sorted(results) == ["INSUFFICIENT_FUNDS", "SUCCESS"]
    assert balance(client) == 20000
