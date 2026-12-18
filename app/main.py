"""Приложение FastAPI «Турагентство: заявки на тур»."""
from fastapi import FastAPI
from fastapi.responses import JSONResponse
from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError

from app.api import router
from app.db import engine
from app.errors import error_body, register_error_handlers
from app.schemas import ErrorOut, HealthOut

app = FastAPI(title="Турагентство: заявки на тур", version="1.0.0")
register_error_handlers(app)
app.include_router(router)


@app.get("/health", response_model=HealthOut, responses={503: {"model": ErrorOut}})
def health():
    try:
        with engine.connect() as conn:
            conn.execute(text("SELECT 1"))
    except SQLAlchemyError as exc:
        return JSONResponse(
            error_body("db_unavailable", f"База данных недоступна: {exc.__class__.__name__}"),
            status_code=503,
        )
    return HealthOut(status="ok", db="ok")
