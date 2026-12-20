from typing import Annotated, Literal
from uuid import UUID

from fastapi import Header
from pydantic import BaseModel, Field

MAX_BIGINT = 2**63 - 1
UserId = Annotated[int, Header(alias="X-User-Id", gt=0, le=MAX_BIGINT, examples=[42])]
Amount = Annotated[int, Field(strict=True, gt=0, le=MAX_BIGINT, description="Сумма в копейках")]


class PaymentRequested(BaseModel):
    event_id: UUID
    order_id: UUID
    user_id: int = Field(strict=True, gt=0, le=MAX_BIGINT)
    amount: Amount


class PaymentResult(BaseModel):
    event_id: UUID
    order_id: UUID
    result: Literal["SUCCESS", "NO_ACCOUNT", "INSUFFICIENT_FUNDS"]
