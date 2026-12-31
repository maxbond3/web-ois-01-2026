import pytest

from tests.conftest import in_days

def new_event(world, **fields) -> dict:
    body = {
        "title": "Новая лекция", "club_id": world["it"].id, "room_id": world["small"].id,
        "starts_at": in_days(2, 18).isoformat(), "ends_at": in_days(2, 20).isoformat(), "capacity": 2,
    }

    return body | fields

def test_organizer_creates_pending_event(client_for, world):
    response = client_for(world["irina"]).post("/api/events", json=new_event(world))
    assert response.status_code == 201
    assert response.json()["status"] == "pending"
    assert response.json()["free_seats"] == 2

@pytest.mark.parametrize(
    ("start", "end", "code"),
    [
        (18, 20, 409),
        (19, 21, 409),
        (17, 19, 409),
        (20, 22, 201),
        (16, 18, 201),
    ],
)
def test_room_overlap(client_for, world, make_event, start, end, code):
    make_event(title="Занято", starts_at=in_days(2, 18), ends_at=in_days(2, 20))
    body = new_event(world, starts_at=in_days(2, start).isoformat(), ends_at=in_days(2, end).isoformat())
    response = client_for(world["irina"]).post("/api/events", json=body)
    assert response.status_code == code
    if code == 409:
        assert "Занято" in response.json()["detail"]

def test_cancelled_event_does_not_hold_room(client_for, world, make_event):
    make_event(status="cancelled", starts_at=in_days(2, 18), ends_at=in_days(2, 20))
    assert client_for(world["irina"]).post("/api/events", json=new_event(world)).status_code == 201

def test_capacity_not_above_room(client_for, world):
    response = client_for(world["irina"]).post("/api/events", json=new_event(world, capacity=3))
    assert response.status_code == 409
    assert "вмещает 2" in response.json()["detail"]

def test_end_after_start(client_for, world):
    body = new_event(world, starts_at=in_days(2, 20).isoformat(), ends_at=in_days(2, 18).isoformat())
    assert client_for(world["irina"]).post("/api/events", json=body).status_code == 422

def test_afisha_shows_only_published(client_for, make_event):
    make_event(title="Опубликовано")
    make_event(title="На модерации", status="pending", starts_at=in_days(3, 18), ends_at=in_days(3, 20))
    titles = [item["title"] for item in client_for().get("/api/events").json()["items"]]
    assert titles == ["Опубликовано"]

@pytest.mark.parametrize(("who", "code"), [(None, 404), ("anna", 404), ("gleb", 404), ("irina", 200), ("admin", 200)])
def test_unpublished_visible_only_to_own(client_for, world, make_event, who, code):
    event = make_event(status="pending")
    client = client_for(world[who] if who else None)
    assert client.get(f"/api/events/{event.id}").status_code == code

def test_update_event_rules(client_for, world, make_event):
    event = make_event(title="Исходное", starts_at=in_days(2, 18), ends_at=in_days(2, 20), capacity=2)
    make_event(title="Соседнее", starts_at=in_days(2, 20), ends_at=in_days(2, 22), capacity=2)

    irina = client_for(world["irina"])
    gleb = client_for(world["gleb"])

    # BR-8: чужой организатор не может менять мероприятие
    assert gleb.patch(f"/api/events/{event.id}", json={"title": "Чужое"}).status_code == 403

    # BR-1: сдвиг на время соседнего мероприятия -> 409
    r_overlap = irina.patch(
        f"/api/events/{event.id}",
        json={"starts_at": in_days(2, 19).isoformat(), "ends_at": in_days(2, 21).isoformat()},
    )
    assert r_overlap.status_code == 409

    # BR-6: вместимость больше аудитории -> 409
    assert irina.patch(f"/api/events/{event.id}", json={"capacity": 3}).status_code == 409

    # BR-7: окончание раньше начала -> 422
    r_order = irina.patch(
        f"/api/events/{event.id}",
        json={"starts_at": in_days(2, 20).isoformat(), "ends_at": in_days(2, 18).isoformat()},
    )
    assert r_order.status_code == 422

def test_update_event_shift_within_own_slot_does_not_conflict_with_self(client_for, world, make_event):
    event = make_event(title="Сдвиг", starts_at=in_days(2, 18), ends_at=in_days(2, 20), capacity=2)
    irina = client_for(world["irina"])

    response = irina.patch(
        f"/api/events/{event.id}",
        json={"starts_at": in_days(2, 19).isoformat(), "ends_at": in_days(2, 21).isoformat()},
    )
    assert response.status_code == 200
    assert response.json()["starts_at"].startswith(in_days(2, 19).strftime("%Y-%m-%dT19:00"))

def test_delete_event_permissions_and_cascades_registrations(client_for, world, make_event):
    event = make_event(title="Удаляемое")
    anna = client_for(world["anna"])
    gleb = client_for(world["gleb"])
    irina = client_for(world["irina"])

    assert anna.post(f"/api/events/{event.id}/registrations").status_code == 201
    assert len(anna.get("/api/me/registrations").json()) == 1

    # Чужой организатор получает 403
    assert gleb.delete(f"/api/events/{event.id}").status_code == 403

    # Свой организатор удаляет -> 204, мероприятие и записи исчезают
    assert irina.delete(f"/api/events/{event.id}").status_code == 204
    assert irina.get(f"/api/events/{event.id}").status_code == 404
    assert anna.get("/api/me/registrations").json() == []
