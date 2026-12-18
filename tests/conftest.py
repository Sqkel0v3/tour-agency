import uuid
from datetime import date, timedelta

import pytest
from fastapi.testclient import TestClient

from app.main import app

API = "/api/v1/tour-requests"


@pytest.fixture(scope="session")
def client():
    with TestClient(app) as c:
        yield c


def headers(role: str, actor: str = "test-user") -> dict:
    return {"X-Role": role, "X-Actor": actor}


def new_request_body(days_to_departure: int = 30, **overrides) -> dict:
    departure = date.today() + timedelta(days=days_to_departure)
    body = {
        "client_name": "Иванов Иван",
        "destination": f"Турция-{uuid.uuid4().hex[:8]}",
        "departure_date": departure.isoformat(),
        "return_date": (departure + timedelta(days=10)).isoformat(),
        "travelers_count": 2,
        "budget": "250000.00",
    }
    body.update(overrides)
    return body


@pytest.fixture
def create(client):
    def _create(**kwargs) -> dict:
        resp = client.post(API, json=new_request_body(**kwargs), headers=headers("client"))
        assert resp.status_code == 201, resp.text
        return resp.json()
    return _create


@pytest.fixture
def act(client):
    def _act(request_id: str, action: str, role: str, expected: int = 200, **body):
        resp = client.post(f"{API}/{request_id}/actions/{action}", json=body or None,
                           headers=headers(role))
        assert resp.status_code == expected, resp.text
        return resp.json()
    return _act
