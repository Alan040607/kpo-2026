from fastapi import HTTPException
from psycopg.errors import NumericValueOutOfRange
from pydantic import BaseModel, Field

from common.db import connect
from common.http import create_app
from common.models import Amount, UserId

app = create_app(
    prefix="/accounts",
    title="ВышМаркет · Счета",
    description="Передайте X-User-Id. Все суммы указаны в копейках.",
)


class TopUp(BaseModel):
    amount: Amount = Field(examples=[100000])


class Account(BaseModel):
    user_id: int
    balance: int = Field(description="Баланс в копейках", examples=[100000])


@app.post(
    "/accounts",
    status_code=201,
    summary="Открыть счёт",
    responses={409: {"description": "Счёт уже открыт"}},
)
def create_account(user_id: UserId) -> Account:
    with connect() as db:
        row = db.execute(
            """INSERT INTO accounts (user_id) VALUES (%s)
               ON CONFLICT (user_id) DO NOTHING RETURNING user_id, balance""",
            (user_id,),
        ).fetchone()
        if row is None:
            raise HTTPException(409, "Счёт уже открыт")
        return Account(**row)


@app.post(
    "/accounts/top-up", summary="Пополнить счёт", responses={404: {"description": "Счёт не найден"}}
)
def top_up(user_id: UserId, data: TopUp) -> Account:
    try:
        with connect() as db:
            row = db.execute(
                """UPDATE accounts SET balance = balance + %s
                   WHERE user_id = %s RETURNING user_id, balance""",
                (data.amount, user_id),
            ).fetchone()
    except NumericValueOutOfRange:
        raise HTTPException(422, "Превышен максимальный баланс") from None
    if row is None:
        raise HTTPException(404, "Счёт не найден")
    return Account(**row)


@app.get(
    "/accounts/balance",
    summary="Посмотреть баланс",
    responses={404: {"description": "Счёт не найден"}},
)
def get_balance(user_id: UserId) -> Account:
    with connect() as db:
        row = db.execute(
            "SELECT user_id, balance FROM accounts WHERE user_id = %s", (user_id,)
        ).fetchone()
    if row is None:
        raise HTTPException(404, "Счёт не найден")
    return Account(**row)
