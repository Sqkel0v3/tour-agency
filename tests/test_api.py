from urllib.parse import quote

import pytest
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError

from app.db import engine
from tests.conftest import API, headers, new_request_body


def test_health(client):
    resp = client.get("/health")
    assert resp.status_code == 200
    assert resp.json() == {"status": "ok", "db": "ok"}


def test_create_request(client, create):
    body = create()
    assert body["status"] == "draft"
    assert body["number"].startswith("TR-")
    assert client.get(f"{API}/{body['id']}").json()["id"] == body["id"]

    history = client.get(f"{API}/{body['id']}/history").json()
    assert len(history) == 1
    assert history[0]["action"] == "create"
    assert history[0]["from_status"] is None
    assert history[0]["to_status"] == "draft"


def test_create_only_by_client(client):
    resp = client.post(API, json=new_request_body(), headers=headers("manager"))
    assert resp.status_code == 403
    assert resp.json()["error"] == "forbidden"


def test_perform_action_writes_history(client, create, act):
    req = create()
    body = act(req["id"], "submit", "client", comment="Прошу подобрать тур")
    assert body["status"] == "on_review"

    last = client.get(f"{API}/{req['id']}/history").json()[-1]
    assert (last["action"], last["from_status"], last["to_status"]) == (
        "submit", "draft", "on_review")
    assert last["actor_role"] == "client"
    assert last["comment"] == "Прошу подобрать тур"


def test_actor_in_cyrillic_via_url_encoding(client, create):
    req = create()
    resp = client.post(f"{API}/{req['id']}/actions/submit",
                       headers={"X-Role": "client", "X-Actor": quote("Иванов Иван")})
    assert resp.status_code == 200, resp.text
    assert client.get(f"{API}/{req['id']}/history").json()[-1]["actor"] == "Иванов Иван"


def test_role_without_permission_gets_403(create, act):
    req = create()
    body = act(req["id"], "submit", "manager", expected=403)
    assert body["error"] == "forbidden"


def test_action_not_allowed_in_state_gets_409(create, act):
    req = create()
    body = act(req["id"], "send_to_operator", "manager", expected=409)
    assert body["error"] == "invalid_transition"


def test_condition_departure_too_soon_gets_422(client, create, act):
    req = create(days_to_departure=5)  # меньше 7 дней
    act(req["id"], "submit", "client")
    body = act(req["id"], "send_to_operator", "manager", expected=422)
    assert body["error"] == "condition_failed"
    # транзакция откатилась: статус и история не изменились
    assert client.get(f"{API}/{req['id']}").json()["status"] == "on_review"
    assert len(client.get(f"{API}/{req['id']}/history").json()) == 2


def test_rework_and_resubmit(create, act):
    req = create()
    act(req["id"], "submit", "client")
    body = act(req["id"], "return_for_rework", "manager", expected=422)  # без причины
    assert body["error"] == "validation_error"
    body = act(req["id"], "return_for_rework", "manager", comment="Уточните даты")
    assert body["status"] == "needs_rework"
    body = act(req["id"], "submit", "client", travelers_count=3)
    assert body["status"] == "on_review"
    assert body["travelers_count"] == 3


def test_full_path_with_parallel_branches(client, create, act):
    req = create()
    rid = req["id"]
    act(rid, "submit", "client")
    act(rid, "send_to_operator", "manager")
    body = act(rid, "confirm_booking", "operator", tour_price="240000.00")
    assert body["status"] == "awaiting_payment"

    body = act(rid, "confirm_payment", "accountant", expected=422, paid_amount="100000")
    assert body["error"] == "condition_failed"  # нужна доплата, статус прежний
    body = act(rid, "confirm_payment", "accountant", paid_amount="240000")
    assert body["status"] == "in_fulfillment"

    body = act(rid, "pay_operator", "accountant")
    assert (body["status"], body["operator_paid"], body["documents_issued"]) == (
        "in_fulfillment", True, False)
    body = act(rid, "issue_documents", "manager")
    assert (body["status"], body["close_reason"]) == ("completed", "completed")

    actions = [h["action"] for h in client.get(f"{API}/{rid}/history").json()]
    assert actions == ["create", "submit", "send_to_operator", "confirm_booking",
                       "confirm_payment", "pay_operator", "issue_documents"]


def test_cancel_from_several_states_and_final_state(client, create, act):
    draft = create()
    assert act(draft["id"], "cancel", "client")["status"] == "cancelled"

    waiting = create()
    act(waiting["id"], "submit", "client")
    act(waiting["id"], "send_to_operator", "manager")
    body = act(waiting["id"], "cancel", "client")
    assert (body["status"], body["refund_required"]) == ("cancelled", False)

    # из конечного состояния переходов нет
    act(waiting["id"], "submit", "client", expected=409)
    resp = client.get(f"{API}/{waiting['id']}/actions", headers=headers("client"))
    assert resp.json()["actions"] == []


def test_available_actions_depend_on_role(client, create, act):
    req = create()
    act(req["id"], "submit", "client")
    manager = client.get(f"{API}/{req['id']}/actions", headers=headers("manager")).json()
    assert manager["status"] == "on_review"
    assert set(manager["actions"]) == {"return_for_rework", "reject", "send_to_operator"}
    client_actions = client.get(f"{API}/{req['id']}/actions", headers=headers("client")).json()
    assert client_actions["actions"] == ["cancel"]


def test_system_expires_by_timer(create, act):
    req = create()
    act(req["id"], "submit", "client")
    act(req["id"], "send_to_operator", "manager")
    body = act(req["id"], "expire", "system")
    assert (body["status"], body["close_reason"]) == ("expired", "no_operator_answer")

    rework = create()
    act(rework["id"], "submit", "client")
    act(rework["id"], "return_for_rework", "manager", comment="Уточните даты")
    body = act(rework["id"], "expire", "system")
    assert (body["status"], body["close_reason"]) == ("expired", "no_rework")


def test_reject_reason_is_kept(client, create, act):
    by_manager = create()
    act(by_manager["id"], "submit", "client")
    act(by_manager["id"], "reject", "manager", expected=422)  # без причины
    body = act(by_manager["id"], "reject", "manager", comment="Нет туров в бюджете")
    assert (body["status"], body["close_reason"]) == ("rejected", "rejected_by_manager")
    assert client.get(f"{API}/{by_manager['id']}/history").json()[-1]["comment"] == (
        "Нет туров в бюджете")

    by_operator = create()
    act(by_operator["id"], "submit", "client")
    act(by_operator["id"], "send_to_operator", "manager")
    body = act(by_operator["id"], "decline_booking", "operator", comment="Нет мест")
    assert (body["status"], body["close_reason"]) == ("rejected", "declined_by_operator")


def test_cancel_after_payment_requires_refund(create, act):
    req = create()
    rid = req["id"]
    act(rid, "submit", "client")
    act(rid, "send_to_operator", "manager")
    act(rid, "confirm_booking", "operator", tour_price="150000")
    act(rid, "confirm_payment", "accountant", paid_amount="150000")
    body = act(rid, "cancel", "client")
    assert (body["status"], body["close_reason"], body["refund_required"]) == (
        "cancelled", "cancelled_by_client", True)


def test_confirm_booking_without_price_gets_422(create, act):
    req = create()
    act(req["id"], "submit", "client")
    act(req["id"], "send_to_operator", "manager")
    body = act(req["id"], "confirm_booking", "operator", expected=422)
    assert body["error"] == "validation_error"
    body = act(req["id"], "confirm_booking", "operator", expected=422, tour_price="0")
    assert body["error"] == "validation_error"


def test_list_filters_and_pagination(client, create, act):
    first = create()
    destination = first["destination"]
    second = create(destination=destination)
    act(second["id"], "submit", "client")

    resp = client.get(API, params={"destination": destination})
    assert resp.status_code == 200
    data = resp.json()
    assert data["total"] == 2
    assert [i["id"] for i in data["items"]] == [second["id"], first["id"]]  # новые первыми

    data = client.get(API, params={"destination": destination,
                                   "status": ["draft", "cancelled"]}).json()
    assert [i["id"] for i in data["items"]] == [first["id"]]

    data = client.get(API, params={"destination": destination, "limit": 1, "offset": 1}).json()
    assert data["total"] == 2 and [i["id"] for i in data["items"]] == [first["id"]]

    assert client.get(API, params={"limit": 101}).status_code == 422


def test_errors_have_single_format(client):
    resp = client.post(API, json=new_request_body(return_date="2000-01-01"),
                       headers=headers("client"))
    assert resp.status_code == 422
    assert set(resp.json()) == {"error", "detail"}
    assert resp.json()["error"] == "validation_error"

    resp = client.get(f"{API}/00000000-0000-0000-0000-000000000000")
    assert resp.status_code == 404
    assert resp.json()["error"] == "not_found"

    resp = client.post(f"{API}/00000000-0000-0000-0000-000000000000/actions/submit",
                       headers={"X-Actor": "no-role"})
    assert resp.status_code == 422
    assert resp.json()["error"] == "validation_error"


def test_history_is_append_only(create):
    req = create()
    with engine.connect() as conn, pytest.raises(DBAPIError, match="только дополняется"):
        conn.execute(text("UPDATE tour_request_history SET actor = 'x' "
                          "WHERE tour_request_id = :id"), {"id": req["id"]})
