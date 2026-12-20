import os
from concurrent.futures import ThreadPoolExecutor

import httpx
import pytest

from tests.helpers import balance, final_status, fund, order


@pytest.mark.parametrize("endpoint", ["BASE_URL", "ORDERS_URL", "PAYMENTS_URL"])
def test_swagger(endpoint):
    services = {
        "ORDERS_URL": ("orders", {"/orders", "/orders/{order_id}"}),
        "PAYMENTS_URL": ("accounts", {"/accounts", "/accounts/top-up", "/accounts/balance"}),
    }
    with httpx.Client(base_url=os.environ[endpoint]) as api:
        for service, (prefix, paths) in services.items():
            if endpoint == "BASE_URL" or endpoint == service:
                check_docs(api, prefix, paths)
            else:
                assert api.get(f"/{prefix}/openapi.json").status_code == 404


def check_docs(api, prefix, paths):
    docs = api.get(f"/{prefix}/docs")
    assert docs.status_code == 200 and f"/{prefix}/openapi.json" in docs.text
    for asset in ("swagger-ui-bundle.js", "swagger-ui.css", "favicon.png"):
        url = str(api.base_url.join(f"/{prefix}/docs/{asset}"))
        assert url in docs.text
        assert api.get(url).raise_for_status().content
    schema = api.get(f"/{prefix}/openapi.json").json()["paths"]
    assert set(schema) == paths
    assert sum(len(methods) for methods in schema.values()) == 3
    for methods in schema.values():
        for operation in methods.values():
            assert any(p["name"] == "X-User-Id" and p["required"] for p in operation["parameters"])


def test_direct_ports(client):
    with (
        httpx.Client(base_url=os.environ["PAYMENTS_URL"], headers=client.headers) as payments,
        httpx.Client(base_url=os.environ["ORDERS_URL"], headers=client.headers) as orders,
    ):
        fund(payments, 100000)
        oid = order(orders, 30000)
        assert final_status(orders, oid) == "FINISHED"
        assert orders.get("/orders").json() == client.get("/orders").json()
        assert balance(payments) == balance(client) == 70000


def test_account_and_orders(client):
    fund(client, 100000)
    assert client.post("/accounts").status_code == 409
    first = order(client, 30000)
    assert final_status(client, first) == "FINISHED"
    assert balance(client) == 70000
    second = order(client, 90000)
    assert final_status(client, second) == "CANCELLED"
    assert balance(client) == 70000
    rows = client.get("/orders").json()
    assert [row["id"] for row in rows] == [second, first]
    assert all(row["user_id"] == int(client.headers["X-User-Id"]) for row in rows)


def test_no_account(client, payments_db):
    assert client.get("/accounts/balance").status_code == 404
    assert client.post("/accounts/top-up", json={"amount": 1}).status_code == 404
    oid = order(client, 100)
    assert final_status(client, oid) == "CANCELLED"
    assert client.get("/accounts/balance").status_code == 404
    payment = payments_db.execute(
        "SELECT result FROM payments WHERE order_id = %s", (oid,)
    ).fetchone()
    assert payment["result"] == "NO_ACCOUNT"


def test_user_isolation(client):
    fund(client, 500)
    oid = order(client, 500)
    assert final_status(client, oid) == "FINISHED"
    assert balance(client) == 0
    other = {"X-User-Id": str(int(client.headers["X-User-Id"]) + 1)}
    assert client.get("/orders", headers=other).json() == []
    assert client.get(f"/orders/{oid}", headers=other).status_code == 404
    assert client.get("/accounts/balance", headers=other).status_code == 404


@pytest.mark.parametrize("value", [0, -1, 0.5, True, "100", 2**63])
def test_bad_amount(client, value):
    assert client.post("/accounts/top-up", json={"amount": value}).status_code == 422
    body = {"amount": value, "description": "Кружка"}
    assert client.post("/orders", json=body).status_code == 422


def test_bad_request(client):
    del client.headers["X-User-Id"]
    assert client.get("/orders").status_code == 422
    assert client.post("/accounts", headers={"X-User-Id": "0"}).status_code == 422
    body = {"amount": 1, "description": "   "}
    assert client.post("/orders", json=body, headers={"X-User-Id": "1"}).status_code == 422


def test_invalid_description(client):
    body = {"amount": 100, "description": "Книга\x00"}
    assert client.post("/orders", json=body).status_code == 422
    assert client.get("/orders").json() == []


def test_concurrent_account_creation(client):
    with ThreadPoolExecutor(max_workers=5) as pool:
        statuses = list(pool.map(lambda _: client.post("/accounts").status_code, range(5)))
    assert sorted(statuses) == [201, 409, 409, 409, 409]
    assert balance(client) == 0


def test_concurrent_top_ups(client):
    assert client.post("/accounts").status_code == 201

    def add(_):
        return client.post("/accounts/top-up", json={"amount": 5000}).status_code

    with ThreadPoolExecutor(max_workers=10) as pool:
        assert list(pool.map(add, range(20))) == [200] * 20
    assert balance(client) == 100000


def test_concurrent_orders(client):
    fund(client, 100000)
    with ThreadPoolExecutor(max_workers=2) as pool:
        ids = list(pool.map(lambda amount: order(client, amount), [80000, 80000]))
    assert sorted(final_status(client, oid) for oid in ids) == ["CANCELLED", "FINISHED"]
    assert balance(client) == 20000


def test_balance_overflow(client):
    fund(client, 2**63 - 1)
    assert client.post("/accounts/top-up", json={"amount": 1}).status_code == 422
    assert balance(client) == 2**63 - 1
