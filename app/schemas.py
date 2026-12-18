"""Схемы запросов и ответов (Pydantic)."""
import uuid
from datetime import date, datetime
from decimal import Decimal
from typing import Annotated

from pydantic import BaseModel, ConfigDict, Field, model_validator

Money = Annotated[Decimal, Field(max_digits=12, decimal_places=2)]


class TourRequestCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    client_name: str = Field(min_length=1, max_length=200)
    destination: str = Field(min_length=1, max_length=200)
    departure_date: date
    return_date: date
    travelers_count: int = Field(ge=1, le=50)
    budget: Money = Field(gt=0)

    @model_validator(mode="after")
    def check_dates(self):
        if self.departure_date < date.today():
            raise ValueError("Дата вылета не может быть в прошлом")
        if self.return_date < self.departure_date:
            raise ValueError("Дата возвращения не может быть раньше даты вылета")
        return self


class ActionRequest(BaseModel):
    """Тело действия: комментарий и поля заявки, которые меняет действие."""

    model_config = ConfigDict(extra="forbid")

    comment: str | None = Field(default=None, max_length=1000)
    # submit: клиент может исправить поля заявки
    client_name: str | None = Field(default=None, min_length=1, max_length=200)
    destination: str | None = Field(default=None, min_length=1, max_length=200)
    departure_date: date | None = None
    return_date: date | None = None
    travelers_count: int | None = Field(default=None, ge=1, le=50)
    budget: Money | None = Field(default=None, gt=0)
    # confirm_booking: итоговая стоимость тура от туроператора
    tour_price: Money | None = Field(default=None, gt=0)
    # confirm_payment: сумма, внесённая клиентом
    paid_amount: Money | None = Field(default=None, ge=0)


class TourRequestOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    number: str
    status: str
    created_at: datetime
    updated_at: datetime
    client_name: str
    destination: str
    departure_date: date
    return_date: date
    travelers_count: int
    budget: Decimal
    tour_price: Decimal | None
    paid_amount: Decimal
    operator_paid: bool
    documents_issued: bool
    close_reason: str | None
    refund_required: bool


class TourRequestList(BaseModel):
    items: list[TourRequestOut]
    total: int


class AvailableActions(BaseModel):
    status: str
    role: str
    actions: list[str]


class HistoryEntry(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    action: str
    from_status: str | None
    to_status: str
    actor_role: str
    actor: str
    comment: str | None
    occurred_at: datetime


class ErrorOut(BaseModel):
    error: str
    detail: str


class HealthOut(BaseModel):
    status: str
    db: str
