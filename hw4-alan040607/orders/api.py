from typing import Literal
from uuid import UUID, uuid4

from fastapi import HTTPException
from pydantic import BaseModel, ConfigDict, Field

from common.db import connect, save_event
from common.http import create_app
from common.models import Amount, PaymentRequested, UserId

app = create_app(
    prefix="/orders",
    title="ВышМаркет · Заказы",
    description="Укажите X-User-Id и сумму в копейках. После создания заказа проверьте статус по id.",
)


class NewOrder(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True)
    amount: Amount = Field(examples=[30000])
    description: str = Field(
        min_length=1, max_length=500, pattern=r"^[^\x00]+$", examples=["Кружка ВышМаркет"]
    )


class Order(NewOrder):
    id: UUID
    user_id: int
    status: Literal["NEW", "FINISHED", "CANCELLED"]


def insert_order(db, user_id: int, data: NewOrder) -> Order:
    order = Order(id=uuid4(), user_id=user_id, status="NEW", **data.model_dump())
    db.execute(
        "INSERT INTO orders (id, user_id, amount, description) VALUES (%s, %s, %s, %s)",
        (order.id, user_id, order.amount, order.description),
    )
    event = PaymentRequested(
        event_id=uuid4(), order_id=order.id, user_id=user_id, amount=order.amount
    )
    save_event(db, event)
    return order


@app.post("/orders", status_code=202, summary="Создать заказ и запустить оплату")
def create_order(user_id: UserId, data: NewOrder) -> Order:
    with connect() as db:
        return insert_order(db, user_id, data)


@app.get("/orders", summary="Показать мои заказы")
def list_orders(user_id: UserId) -> list[Order]:
    with connect() as db:
        rows = db.execute(
            """SELECT id, user_id, amount, description, status FROM orders
               WHERE user_id = %s ORDER BY created_at DESC, id""",
            (user_id,),
        ).fetchall()
    return [Order(**row) for row in rows]


@app.get(
    "/orders/{order_id}",
    summary="Узнать статус заказа",
    responses={404: {"description": "Заказ не найден"}},
)
def get_order(order_id: UUID, user_id: UserId) -> Order:
    with connect() as db:
        row = db.execute(
            """SELECT id, user_id, amount, description, status FROM orders
               WHERE id = %s AND user_id = %s""",
            (order_id, user_id),
        ).fetchone()
    if row is None:
        raise HTTPException(404, "Заказ не найден")
    return Order(**row)
