from datetime import date, timedelta
from typing import ClassVar

from app.errors import ConditionFailed, InvalidData
from app.models import TourRequest
from app.schemas import ActionRequest

CLIENT = "client"
MANAGER = "manager"
OPERATOR = "operator"
ACCOUNTANT = "accountant"
SYSTEM = "system"
ROLES = (CLIENT, MANAGER, OPERATOR, ACCOUNTANT, SYSTEM)

Actions = dict[str, frozenset[str]]

OPERATOR_ANSWER_DAYS = 2
PAYMENT_DAYS = 3
DOCUMENTS_DAYS = 2
REWORK_DAYS = 5
MIN_DAYS_BEFORE_DEPARTURE = OPERATOR_ANSWER_DAYS + PAYMENT_DAYS + DOCUMENTS_DAYS

EDITABLE_FIELDS = ("client_name", "destination", "departure_date", "return_date",
                   "travelers_count", "budget")

def check_dates(departure: date, return_: date) -> None:
    if departure < date.today():
        raise InvalidData("Дата вылета не может быть в прошлом")
    if return_ < departure:
        raise InvalidData("Дата возвращения не может быть раньше даты вылета")


def require_comment(data: ActionRequest, what: str) -> None:
    if not (data.comment and data.comment.strip()):
        raise InvalidData(f"Для действия нужно указать {what} в поле comment")


def close(request: TourRequest, status: str, reason: str) -> str:
    request.close_reason = reason
    return status


class RequestState:

    code: ClassVar[str]
    actions: ClassVar[Actions] = {}

    def available_actions(self, role: str) -> list[str]:
        return [a for a, roles in self.actions.items() if role in roles]

    def perform(self, action: str, request: TourRequest, data: ActionRequest) -> str:
        return getattr(self, action)(request, data)


class CancellableMixin:

    def cancel(self, request: TourRequest, data: ActionRequest) -> str:
        if request.paid_amount > 0:
            request.refund_required = True
        return close(request, Cancelled.code, "cancelled_by_client")


class SubmitMixin:

    def submit(self, request: TourRequest, data: ActionRequest) -> str:
        changes = data.model_dump(include=set(EDITABLE_FIELDS), exclude_unset=True)
        for field, value in changes.items():
            if value is None:
                raise InvalidData(f"Поле {field} не может быть пустым")
            setattr(request, field, value)
        check_dates(request.departure_date, request.return_date)
        return OnReview.code


class Draft(SubmitMixin, CancellableMixin, RequestState):
    code = "draft"
    actions: ClassVar[Actions] = {"submit": frozenset({CLIENT}), "cancel": frozenset({CLIENT})}


class OnReview(CancellableMixin, RequestState):
    code = "on_review"
    actions: ClassVar[Actions] = {
        "return_for_rework": frozenset({MANAGER}),
        "reject": frozenset({MANAGER}),
        "send_to_operator": frozenset({MANAGER}),
        "cancel": frozenset({CLIENT}),
    }

    def return_for_rework(self, request: TourRequest, data: ActionRequest) -> str:
        require_comment(data, "что исправить")
        return NeedsRework.code

    def reject(self, request: TourRequest, data: ActionRequest) -> str:
        require_comment(data, "причину отказа")
        return close(request, Rejected.code, "rejected_by_manager")

    def send_to_operator(self, request: TourRequest, data: ActionRequest) -> str:
        earliest = date.today() + timedelta(days=MIN_DAYS_BEFORE_DEPARTURE)
        if request.departure_date < earliest:
            raise ConditionFailed(
                f"До вылета должно быть не меньше {MIN_DAYS_BEFORE_DEPARTURE} дней: "
                f"дата вылета {request.departure_date}, допустима не раньше {earliest}"
            )
        return AwaitingOperator.code


class NeedsRework(SubmitMixin, CancellableMixin, RequestState):
    code = "needs_rework"
    actions: ClassVar[Actions] = {
        "submit": frozenset({CLIENT}),
        "expire": frozenset({SYSTEM}),
        "cancel": frozenset({CLIENT}),
    }

    def expire(self, request: TourRequest, data: ActionRequest) -> str:
        return close(request, Expired.code, "no_rework")


class AwaitingOperator(CancellableMixin, RequestState):
    code = "awaiting_operator"
    actions: ClassVar[Actions] = {
        "confirm_booking": frozenset({OPERATOR}),
        "decline_booking": frozenset({OPERATOR}),
        "expire": frozenset({SYSTEM}),
        "cancel": frozenset({CLIENT}),
    }

    def confirm_booking(self, request: TourRequest, data: ActionRequest) -> str:
        if data.tour_price is None:
            raise InvalidData("Для подтверждения брони нужно передать tour_price")
        request.tour_price = data.tour_price
        return AwaitingPayment.code

    def decline_booking(self, request: TourRequest, data: ActionRequest) -> str:
        return close(request, Rejected.code, "declined_by_operator")

    def expire(self, request: TourRequest, data: ActionRequest) -> str:
        return close(request, Expired.code, "no_operator_answer")


class AwaitingPayment(CancellableMixin, RequestState):
    code = "awaiting_payment"
    actions: ClassVar[Actions] = {
        "confirm_payment": frozenset({ACCOUNTANT}),
        "expire": frozenset({SYSTEM}),
        "cancel": frozenset({CLIENT}),
    }

    def confirm_payment(self, request: TourRequest, data: ActionRequest) -> str:
        if data.paid_amount is None:
            raise InvalidData("Для подтверждения оплаты нужно передать paid_amount")
        if data.paid_amount < request.tour_price:
            raise ConditionFailed(
                f"Оплачено {data.paid_amount}, а стоимость тура {request.tour_price}: "
                "нужна доплата"
            )
        request.paid_amount = data.paid_amount
        return InFulfillment.code

    def expire(self, request: TourRequest, data: ActionRequest) -> str:
        return close(request, Expired.code, "not_paid")


class InFulfillment(CancellableMixin, RequestState):

    code = "in_fulfillment"
    actions: ClassVar[Actions] = {
        "pay_operator": frozenset({ACCOUNTANT}),
        "issue_documents": frozenset({MANAGER}),
        "cancel": frozenset({CLIENT}),
    }

    @staticmethod
    def _next(request: TourRequest) -> str:
        if request.operator_paid and request.documents_issued:
            return close(request, Completed.code, "completed")
        return InFulfillment.code

    def pay_operator(self, request: TourRequest, data: ActionRequest) -> str:
        if request.operator_paid:
            raise ConditionFailed("Оплата туроператору уже перечислена")
        request.operator_paid = True
        return self._next(request)

    def issue_documents(self, request: TourRequest, data: ActionRequest) -> str:
        if request.documents_issued:
            raise ConditionFailed("Документы уже оформлены")
        request.documents_issued = True
        return self._next(request)


class Completed(RequestState):
    code = "completed"


class Rejected(RequestState):
    code = "rejected"


class Expired(RequestState):
    code = "expired"


class Cancelled(RequestState):
    code = "cancelled"


STATE_CLASSES: dict[str, type[RequestState]] = {
    cls.code: cls
    for cls in (Draft, OnReview, NeedsRework, AwaitingOperator, AwaitingPayment,
                InFulfillment, Completed, Rejected, Expired, Cancelled)
}
INITIAL_STATE = Draft.code
ALL_ACTIONS = frozenset(a for cls in STATE_CLASSES.values() for a in cls.actions)


def state_for(status: str) -> RequestState:
    return STATE_CLASSES[status]()
