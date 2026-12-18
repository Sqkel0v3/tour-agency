"""Эндпоинты /api/v1/tour-requests."""
import uuid
from collections.abc import Iterator
from datetime import datetime
from typing import Annotated
from urllib.parse import unquote

from fastapi import APIRouter, Depends, Header, Query
from sqlalchemy.orm import Session

from app import service
from app.db import SessionLocal
from app.schemas import (
    ActionRequest,
    AvailableActions,
    ErrorOut,
    HistoryEntry,
    TourRequestCreate,
    TourRequestList,
    TourRequestOut,
)


def get_session() -> Iterator[Session]:
    with SessionLocal() as session:
        yield session


SessionDep = Annotated[Session, Depends(get_session)]
RoleHeader = Annotated[str, Header(alias="X-Role", min_length=1)]


def actor_header(x_actor: Annotated[str, Header(alias="X-Actor", min_length=1, max_length=600)]):
    """Имя исполнителя из X-Actor.

    Значение заголовка HTTP однобайтовое, поэтому имя на кириллице передаётся
    в URL-кодировке (%D0%98...); «сырые» байты UTF-8 тоже принимаются.
    """
    try:
        x_actor = x_actor.encode("latin-1").decode("utf-8")
    except (UnicodeEncodeError, UnicodeDecodeError):
        pass
    return unquote(x_actor).strip()[:200]


ActorHeader = Annotated[str, Depends(actor_header)]

ERRORS = {code: {"model": ErrorOut} for code in (403, 404, 409, 422)}
router = APIRouter(prefix="/api/v1/tour-requests", tags=["tour-requests"], responses=ERRORS)


@router.post("", status_code=201, response_model=TourRequestOut)
def create(data: TourRequestCreate, session: SessionDep, role: RoleHeader, actor: ActorHeader):
    return service.create_request(session, data, role, actor)


@router.get("", response_model=TourRequestList)
def list_requests(
    session: SessionDep,
    status: Annotated[list[str] | None, Query()] = None,
    created_from: datetime | None = None,
    created_to: datetime | None = None,
    destination: Annotated[str | None, Query(max_length=200)] = None,
    client_name: Annotated[str | None, Query(max_length=200)] = None,
    limit: Annotated[int, Query(ge=1, le=100)] = 20,
    offset: Annotated[int, Query(ge=0)] = 0,
):
    items, total = service.list_requests(
        session, statuses=status, created_from=created_from, created_to=created_to,
        destination=destination, client_name=client_name, limit=limit, offset=offset,
    )
    return TourRequestList(items=items, total=total)


@router.get("/{request_id}", response_model=TourRequestOut)
def get_one(request_id: uuid.UUID, session: SessionDep):
    return service.get_request(session, request_id)


@router.get("/{request_id}/actions", response_model=AvailableActions)
def actions(request_id: uuid.UUID, session: SessionDep, role: RoleHeader):
    status, available = service.available_actions(session, request_id, role)
    return AvailableActions(status=status, role=role, actions=available)


@router.post("/{request_id}/actions/{action}", response_model=TourRequestOut)
def perform(
    request_id: uuid.UUID, action: str, session: SessionDep,
    role: RoleHeader, actor: ActorHeader, data: ActionRequest | None = None,
):
    return service.perform_action(
        session, request_id, action, data or ActionRequest(), role, actor
    )


@router.get("/{request_id}/history", response_model=list[HistoryEntry])
def get_history(request_id: uuid.UUID, session: SessionDep):
    return service.history(session, request_id)
