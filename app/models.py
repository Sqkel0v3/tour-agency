"""Таблицы заявки на тур и истории действий."""
import uuid
from datetime import date, datetime
from decimal import Decimal

from sqlalchemy import (
    BigInteger,
    CheckConstraint,
    Date,
    DateTime,
    ForeignKey,
    Identity,
    Integer,
    Numeric,
    Sequence,
    String,
    Text,
    Uuid,
    func,
    text,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.db import Base

STATUSES = (
    "draft",
    "on_review",
    "needs_rework",
    "awaiting_operator",
    "awaiting_payment",
    "in_fulfillment",
    "completed",
    "rejected",
    "expired",
    "cancelled",
)
_STATUS_LIST = ", ".join(f"'{s}'" for s in STATUSES)

# Причина закрытия заявки (заполняется при переходе в конечное состояние)
CLOSE_REASONS = (
    "completed",
    "rejected_by_manager",
    "declined_by_operator",
    "no_operator_answer",
    "not_paid",
    "no_rework",
    "cancelled_by_client",
)
_REASON_LIST = ", ".join(f"'{r}'" for r in CLOSE_REASONS)

number_seq = Sequence("tour_request_number_seq", metadata=Base.metadata)


class TourRequest(Base):
    __tablename__ = "tour_requests"
    __table_args__ = (
        CheckConstraint(f"status IN ({_STATUS_LIST})", name="ck_tour_requests_status"),
        CheckConstraint("return_date >= departure_date", name="ck_tour_requests_dates"),
        CheckConstraint("travelers_count > 0", name="ck_tour_requests_travelers"),
        CheckConstraint("budget > 0", name="ck_tour_requests_budget"),
        CheckConstraint("tour_price IS NULL OR tour_price > 0", name="ck_tour_requests_price"),
        CheckConstraint("paid_amount >= 0", name="ck_tour_requests_paid"),
        CheckConstraint(
            f"close_reason IS NULL OR close_reason IN ({_REASON_LIST})",
            name="ck_tour_requests_close_reason",
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    number: Mapped[str] = mapped_column(
        String(20),
        unique=True,
        nullable=False,
        server_default=text("'TR-' || lpad(nextval('tour_request_number_seq')::text, 6, '0')"),
    )
    status: Mapped[str] = mapped_column(String(30), nullable=False, index=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )

    # Поля предметной области
    client_name: Mapped[str] = mapped_column(String(200), nullable=False)
    destination: Mapped[str] = mapped_column(String(200), nullable=False)
    departure_date: Mapped[date] = mapped_column(Date, nullable=False)
    return_date: Mapped[date] = mapped_column(Date, nullable=False)
    travelers_count: Mapped[int] = mapped_column(Integer, nullable=False)
    budget: Mapped[Decimal] = mapped_column(Numeric(12, 2), nullable=False)
    tour_price: Mapped[Decimal | None] = mapped_column(Numeric(12, 2))
    paid_amount: Mapped[Decimal] = mapped_column(
        Numeric(12, 2), nullable=False, server_default=text("0")
    )

    # Результаты параллельных веток оформления
    operator_paid: Mapped[bool] = mapped_column(nullable=False, server_default=text("false"))
    documents_issued: Mapped[bool] = mapped_column(nullable=False, server_default=text("false"))

    # Итог заявки: причина закрытия и признак возврата оплаты клиенту при отмене
    close_reason: Mapped[str | None] = mapped_column(String(30))
    refund_required: Mapped[bool] = mapped_column(nullable=False, server_default=text("false"))


class TourRequestHistory(Base):
    __tablename__ = "tour_request_history"
    __table_args__ = (
        CheckConstraint(
            f"from_status IS NULL OR from_status IN ({_STATUS_LIST})",
            name="ck_history_from_status",
        ),
        CheckConstraint(f"to_status IN ({_STATUS_LIST})", name="ck_history_to_status"),
    )

    id: Mapped[int] = mapped_column(BigInteger, Identity(), primary_key=True)
    tour_request_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("tour_requests.id", ondelete="RESTRICT"), nullable=False, index=True
    )
    action: Mapped[str] = mapped_column(String(50), nullable=False)
    from_status: Mapped[str | None] = mapped_column(String(30))
    to_status: Mapped[str] = mapped_column(String(30), nullable=False)
    actor_role: Mapped[str] = mapped_column(String(30), nullable=False)
    actor: Mapped[str] = mapped_column(String(200), nullable=False)
    comment: Mapped[str | None] = mapped_column(Text)
    occurred_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
