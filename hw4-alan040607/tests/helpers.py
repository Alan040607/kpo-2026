import time


def wait_for(check, timeout=15):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        value = check()
        if value:
            return value
        time.sleep(0.1)
    raise AssertionError(f"За {timeout} с обработка не завершилась")


def fund(client, amount):
    response = client.post("/accounts")
    assert response.status_code == 201 and response.json()["balance"] == 0
    response = client.post("/accounts/top-up", json={"amount": amount})
    assert response.status_code == 200 and response.json()["balance"] == amount


def balance(client):
    return client.get("/accounts/balance").raise_for_status().json()["balance"]


def order(client, amount):
    response = client.post("/orders", json={"amount": amount, "description": "Кружка"})
    assert response.status_code == 202, response.text
    data = response.json()
    assert data["status"] == "NEW"
    assert data["amount"] == amount and data["description"] == "Кружка"
    return data["id"]


def final_status(client, order_id):
    def read():
        data = client.get(f"/orders/{order_id}").raise_for_status().json()
        return data["status"] if data["status"] != "NEW" else None

    return wait_for(read)
