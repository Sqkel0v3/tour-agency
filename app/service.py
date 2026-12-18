"""Бизнес-операции над заявкой. Каждое действие выполняется в одной транзакции."""
import uuid
from datetime import datetime

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.errors import Forbidden, InvalidData, InvalidTransition, NotFound
from app.models import TourRequest, TourRequestHistory
from app.schemas import ActionRequest, TourRequestCreate
from app.states import ALL_ACTIONS, CLIENT, INITIAL_STATE, ROLES, state_for


def check_role(role: str) -> None:
    if role not in ROLES:
        raise InvalidData(f"Неизвестная роль {role!r}, допустимы: {', '.join(ROLES)}")


def _get(session: Session, request_id: uuid.UUID, lock: bool = False) -> TourRequest:
    request = session.get(TourRequest, request_id, with_for_update=lock)
    if request is None:
        raise NotFound(f"Заявка {request_id} не найдена")
    return request


def _add_history(session, request, action, from_status, role, actor, comment):
    session.add(TourRequestHistory(
        tour_request_id=request.id, action=action, from_status=from_status,
        to_status=request.status, actor_role=role, actor=actor, comment=comment,
    ))


def create_request(session: Session, data: TourRequestCreate, role: str, actor: str):
    check_role(role)
    if role != CLIENT:
        raise Forbidden("Создать заявку может только клиент (X-Role: client)")
    with session.begin():
        request = TourRequest(status=INITIAL_STATE, **data.model_dump())
        session.add(request)
        session.flush()
        _add_history(session, request, "create", None, role, actor, None)
    return request


def get_request(session: Session, request_id: uuid.UUID) -> TourRequest:
    return _get(session, request_id)


def list_requests(
    session: Session, *, statuses: list[str] | None, created_from: datetime | None,
    created_to: datetime | None, destination: str | None, client_name: str | None,
    limit: int, offset: int,
):
    conditions = []
    if statuses:
        conditions.append(TourRequest.status.in_(statuses))
    if created_from:
        conditions.append(TourRequest.created_at >= created_from)
    if created_to:
        conditions.append(TourRequest.created_at <= created_to)
    if destination:
        conditions.append(TourRequest.destination.ilike(f"%{destination}%"))
    if client_name:
        conditions.append(TourRequest.client_name.ilike(f"%{client_name}%"))
    total = session.scalar(select(func.count()).select_from(TourRequest).where(*conditions))
    items = session.scalars(
        select(TourRequest).where(*conditions)
        .order_by(TourRequest.created_at.desc(), TourRequest.number.desc())
        .limit(limit).offset(offset)
    ).all()
    return items, total


def available_actions(session: Session, request_id: uuid.UUID, role: str) -> tuple[str, list]:
    check_role(role)
    request = _get(session, request_id)
    return request.status, state_for(request.status).available_actions(role)


def perform_action(
    session: Session, request_id: uuid.UUID, action: str, data: ActionRequest,
    role: str, actor: str,
) -> TourRequest:
    check_role(role)
    if action not in ALL_ACTIONS:
        raise InvalidData(f"Неизвестное действие {action!r}")
    with session.begin():
        request = _get(session, request_id, lock=True)
        state = state_for(request.status)          # состояние восстанавливается по status
        if action not in state.actions:
            raise InvalidTransition(
                f"Действие {action!r} недопустимо в состоянии {request.status!r}"
            )
        if role not in state.actions[action]:
            raise Forbidden(f"Роль {role!r} не может выполнять действие {action!r}")
        from_status = request.status
        request.status = state.perform(action, request, data)
        request.updated_at = func.now()
        _add_history(session, request, action, from_status, role, actor, data.comment)
        session.flush()
        session.refresh(request)
    return request


def history(session: Session, request_id: uuid.UUID):
    _get(session, request_id)
    return session.scalars(
        select(TourRequestHistory)
        .where(TourRequestHistory.tour_request_id == request_id)
        .order_by(TourRequestHistory.id)
    ).all()
