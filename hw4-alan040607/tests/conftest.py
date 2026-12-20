import os
from uuid import uuid4

import httpx
import psycopg
import pytest
from psycopg.rows import dict_row


@pytest.fixture
def client():
    user_id = uuid4().int % 10**15 + 1
    with httpx.Client(
        base_url=os.environ["BASE_URL"], headers={"X-User-Id": str(user_id)}, timeout=10
    ) as api:
        yield api


@pytest.fixture
def orders_db():
    with psycopg.connect(os.environ["ORDERS_DB"], row_factory=dict_row, autocommit=True) as db:
        yield db


@pytest.fixture
def payments_db():
    with psycopg.connect(os.environ["PAYMENTS_DB"], row_factory=dict_row, autocommit=True) as db:
        yield db
