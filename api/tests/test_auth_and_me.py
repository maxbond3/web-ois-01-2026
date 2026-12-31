import json
import logging

import pytest
from starlette.testclient import TestClient

from app.logs import setup_logging
from app.main import app
from app.settings import Settings
from tests.conftest import PASSWORD, in_days


def test_login_same_error_for_wrong_password_and_unknown_email(client_for, world, caplog):
    client = client_for()
    with caplog.at_level(logging.WARNING, logger="app.auth"):
        r_wrong_pw = client.post("/api/auth/login", json={"email": world["anna"].email, "password": "wrong-password-123"})
        r_unknown = client.post("/api/auth/login", json={"email": "nobody@test.local", "password": "wrong-password-123"})

    assert r_wrong_pw.status_code == 401
    assert r_unknown.status_code == 401
    assert r_wrong_pw.json() == r_unknown.json()

    warn_records = [r for r in caplog.records if getattr(r, "action", None) == "login_failed"]
    assert len(warn_records) == 2
    assert warn_records[0].levelno == logging.WARNING
    assert warn_records[0].email == world["anna"].email
    assert warn_records[1].email == "nobody@test.local"


def test_logout_invalidates_session(client_for, world):
    anna = client_for(world["anna"])
    assert anna.get("/api/auth/me").status_code == 200
    assert anna.post("/api/auth/logout").status_code == 204
    assert anna.get("/api/auth/me").status_code == 401


def test_my_registrations_active_sorted_and_isolated(client_for, world, make_event):
    later = make_event(title="Позже", starts_at=in_days(5, 18), ends_at=in_days(5, 20))
    sooner = make_event(title="Раньше", starts_at=in_days(2, 18), ends_at=in_days(2, 20))
    cancelled_ev = make_event(title="Отменённое", starts_at=in_days(3, 18), ends_at=in_days(3, 20))
    other_ev = make_event(title="Чужое", starts_at=in_days(1, 18), ends_at=in_days(1, 20))

    anna = client_for(world["anna"])
    boris = client_for(world["boris"])

    assert anna.post(f"/api/events/{later.id}/registrations").status_code == 201
    assert anna.post(f"/api/events/{sooner.id}/registrations").status_code == 201
    assert anna.post(f"/api/events/{cancelled_ev.id}/registrations").status_code == 201
    assert anna.delete(f"/api/events/{cancelled_ev.id}/registrations/me").status_code == 204
    assert boris.post(f"/api/events/{other_ev.id}/registrations").status_code == 201

    items = anna.get("/api/me/registrations").json()
    assert [item["title"] for item in items] == ["Раньше", "Позже"]


@pytest.mark.parametrize(
    ("setup_case", "expected_reason"),
    [
        ("already_registered", "already_registered"),
        ("not_published", "not_published"),
        ("already_started", "already_started"),
        ("no_seats", "no_seats"),
    ],
)
def test_registration_rejection_reasons_logged(client_for, world, make_event, caplog, setup_case, expected_reason):
    anna = client_for(world["anna"])
    boris = client_for(world["boris"])

    if setup_case == "already_registered":
        ev = make_event()
        assert anna.post(f"/api/events/{ev.id}/registrations").status_code == 201
    elif setup_case == "not_published":
        ev = make_event(status="pending")
    elif setup_case == "already_started":
        ev = make_event(starts_at=in_days(0, 0), ends_at=in_days(2, 0))
    else:
        ev = make_event(capacity=1)
        assert boris.post(f"/api/events/{ev.id}/registrations").status_code == 201

    with caplog.at_level(logging.INFO, logger="app.registrations"):
        resp = anna.post(f"/api/events/{ev.id}/registrations")
    assert resp.status_code == 409

    rejected = [r for r in caplog.records if getattr(r, "action", None) == "register_rejected"]
    assert rejected[-1].reason == expected_reason
    assert rejected[-1].event_id == ev.id
    assert rejected[-1].user_id == world["anna"].id


def test_unhandled_exception_logged_with_request_id_and_hidden_from_client(caplog):
    def boom():
        raise RuntimeError("секретная поломка")

    app.add_api_route("/api/test-boom", boom, methods=["GET"])
    try:
        client = TestClient(app, raise_server_exceptions=False)
        with caplog.at_level(logging.ERROR, logger="app.access"):
            resp = client.get("/api/test-boom", headers={"X-Request-Id": "req-boom-42"})

        assert resp.status_code == 500
        assert "Traceback" not in resp.text
        assert "секретная поломка" not in resp.text

        err = next(r for r in caplog.records if r.levelno == logging.ERROR and r.request_id == "req-boom-42")
        assert err.exc_info is not None
    finally:
        app.router.routes[:] = [r for r in app.router.routes if getattr(r, "path", None) != "/api/test-boom"]


def test_json_log_format(capsys):
    setup_logging(Settings(log_format="json", log_level="INFO"))
    try:
        client = TestClient(app)
        resp = client.get("/api/health", headers={"X-Request-Id": "json-check-1"})
        assert resp.status_code == 200

        captured = capsys.readouterr().out.strip().splitlines()
        assert captured
        for line in captured:
            parsed = json.loads(line)
            assert {"level", "request_id", "message"} <= parsed.keys()
        assert any(json.loads(line)["request_id"] == "json-check-1" for line in captured)
    finally:
        setup_logging(Settings(log_format="text", log_level="INFO"))
