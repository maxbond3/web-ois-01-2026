from datetime import date, datetime, time, timedelta, timezone
from typing import Annotated

from fastapi import APIRouter, HTTPException, Query, status
from pydantic import ValidationError
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.db import SessionDep, violated_constraint
from app.models import Club, Event, Registration, Room
from app.schemas import ErrorResponse, EventCreate, EventPage, EventRead, EventUpdate

router = APIRouter(prefix="/api/events", tags=["Мероприятия"])

NOT_FOUND = {404: {"model": ErrorResponse, "description": "Мероприятие не найдено"}}
CONFLICT = {409: {"model": ErrorResponse, "description": "Нарушено бизнес-правило (BR-1, BR-6)"}}

TOMSK = timezone(timedelta(hours=7))  # часовой пояс вуза: границы дат в фильтрах
ACTIVE = ("pending", "published")     # статусы, при которых мероприятие держит аудиторию


def active_registrations_subquery():
    return (
        select(
            Registration.event_id.label("event_id"),
            func.count(Registration.id).label("taken"),
        )
        .where(Registration.status == "active")
        .group_by(Registration.event_id)
        .subquery()
    )


def serialize_event_with_seats(event: Event, taken: int) -> EventRead:
    fields = ("title", "description", "club_id", "room_id", "starts_at", "ends_at", "capacity")
    data = {name: getattr(event, name) for name in fields}
    return EventRead(id=event.id, free_seats=event.capacity - taken, **data)


def get_event_or_404(session: Session, event_id: int) -> Event:
    event = session.get(Event, event_id)
    if event is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Мероприятие не найдено")
    return event


def get_event_with_seats_or_404(session: Session, event_id: int) -> EventRead:
    reg_counts = active_registrations_subquery()
    stmt = (
        select(Event, func.coalesce(reg_counts.c.taken, 0).label("taken"))
        .outerjoin(reg_counts, reg_counts.c.event_id == Event.id)
        .where(Event.id == event_id)
    )
    row = session.execute(stmt).first()
    if row is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Мероприятие не найдено")
    event, taken = row
    return serialize_event_with_seats(event, taken)


def check_business_rules(session: Session, data: dict, event_id: int | None = None) -> Club:
    club = session.get(Club, data["club_id"])
    if club is None:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, f"Клуба {data['club_id']} нет")
    room = session.get(Room, data["room_id"])
    if room is None:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, f"Аудитории {data['room_id']} нет")

    if data["capacity"] > room.capacity:
        raise HTTPException(
            status.HTTP_409_CONFLICT,
            f"Аудитория «{room.name}» вмещает {room.capacity} человек, а указано {data['capacity']}",
        )

    query = select(Event).where(
        Event.room_id == data["room_id"],
        Event.status.in_(ACTIVE),
        Event.starts_at < data["ends_at"],
        Event.ends_at > data["starts_at"],
        )
    if event_id is not None:
        query = query.where(Event.id != event_id)
    other = session.scalars(query.limit(1)).first()
    if other is not None:
        start = other.starts_at.astimezone(TOMSK)
        end = other.ends_at.astimezone(TOMSK)
        raise HTTPException(
            status.HTTP_409_CONFLICT,
            f"Аудитория «{room.name}» занята: {other.title}, {start:%d.%m %H:%M}–{end:%H:%M}",
        )
    return club


def commit_or_409(session: Session) -> None:
    try:
        session.commit()
    except IntegrityError as exc:
        session.rollback()
        if violated_constraint(exc) == "events_room_no_overlap":
            raise HTTPException(
                status.HTTP_409_CONFLICT, "Аудиторию только что заняли на это время"
            ) from exc
        raise


@router.get("", response_model=EventPage, summary="Афиша")
def list_events(
        session: SessionDep,
        club_id: Annotated[int | None, Query(description="Только мероприятия этого клуба")] = None,
        date_from: Annotated[date | None, Query(description="Начиная с даты, включительно")] = None,
        date_to: Annotated[date | None, Query(description="По дату, включительно")] = None,
        page: Annotated[int, Query(ge=1, description="Номер страницы")] = 1,
        size: Annotated[int, Query(ge=1, le=100, description="Мероприятий на странице")] = 20,
):
    query = select(Event).where(Event.status == "published")
    if club_id is not None:
        query = query.where(Event.club_id == club_id)
    if date_from is not None:
        query = query.where(Event.starts_at >= datetime.combine(date_from, time.min, TOMSK))
    if date_to is not None:
        next_day = date_to + timedelta(days=1)
        query = query.where(Event.starts_at < datetime.combine(next_day, time.min, TOMSK))

    total = session.scalar(select(func.count()).select_from(query.subquery()))
    items = session.scalars(
        query.order_by(Event.starts_at, Event.id).offset((page - 1) * size).limit(size)
    ).all()
    return {"items": items, "total": total, "page": page, "size": size}


@router.get("/{event_id}", response_model=EventRead, responses=NOT_FOUND, summary="Одно мероприятие")
def get_event(event_id: int, session: SessionDep):
    return get_event_or_404(session, event_id)


@router.post(
    "",
    response_model=EventRead,
    status_code=status.HTTP_201_CREATED,
    responses=CONFLICT,
    summary="Создать мероприятие",
)
def create_event(payload: EventCreate, session: SessionDep):
    """Новое мероприятие получает статус «на модерации» (BR-9). Проверяются BR-1 и BR-6."""
    data = payload.model_dump()
    club = check_business_rules(session, data)
    if not club.organizers:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "У клуба нет организатора")
    event = Event(**data, author=club.organizers[0])
    session.add(event)
    commit_or_409(session)
    session.refresh(event)
    return serialize_event_with_seats(event, taken=0)


@router.patch(
    "/{event_id}",
    response_model=EventRead,
    responses={**NOT_FOUND, **CONFLICT},
    summary="Изменить мероприятие",
)
def update_event(event_id: int, payload: EventUpdate, session: SessionDep):
    """Меняет только переданные поля. Результат проверяется по тем же правилам, что и при создании."""
    event = get_event_or_404(session, event_id)
    current = {name: getattr(event, name) for name in EventCreate.model_fields}
    merged = {**current, **payload.model_dump(exclude_unset=True)}
    try:
        checked = EventCreate.model_validate(merged).model_dump()
    except ValidationError as exc:
        errors = exc.errors(include_url=False, include_context=False, include_input=False)
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, errors) from exc
    check_business_rules(session, checked, event_id=event_id)
    for name, value in checked.items():
        setattr(event, name, value)
    commit_or_409(session)
    return event


@router.delete(
    "/{event_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    responses=NOT_FOUND,
    summary="Удалить мероприятие",
)
def delete_event(event_id: int, session: SessionDep):
    session.delete(get_event_or_404(session, event_id))
    session.commit()


@router.post(
    "/{event_id}/registrations",
    status_code=status.HTTP_201_CREATED,
    responses={
        404: {"model": ErrorResponse, "description": "Мероприятие или пользователь не найдены"},
        409: {"model": ErrorResponse, "description": "Мест нет или студент уже записан"},
    },
    summary="Записаться на мероприятие",
)
def register_for_event(event_id: int, payload: RegistrationCreate, session: SessionDep):
    """Записывает студента на опубликованное мероприятие с проверкой свободных мест."""
    event = session.scalar(select(Event).where(Event.id == event_id).with_for_update())
    if event is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Мероприятие не найдено")
    if event.status != "published":
        raise HTTPException(status.HTTP_409_CONFLICT, "Запись открыта только на опубликованные мероприятия")
    if session.get(User, payload.user_id) is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Пользователь не найден")

    taken = session.scalar(
        select(func.count(Registration.id)).where(
            Registration.event_id == event_id,
            Registration.status == "active",
        )
    )
    if taken >= event.capacity:
        raise HTTPException(status.HTTP_409_CONFLICT, "Свободных мест не осталось")

    reg = Registration(event_id=event_id, user_id=payload.user_id)
    session.add(reg)
    try:
        session.commit()
    except IntegrityError as exc:
        session.rollback()
        if violated_constraint(exc) == "registrations_one_active":
            raise HTTPException(status.HTTP_409_CONFLICT, "Вы уже записаны на это мероприятие") from exc
        raise
    return {"id": reg.id, "event_id": reg.event_id, "user_id": reg.user_id, "status": reg.status}


@router.delete(
    "/{event_id}/registrations/{user_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    responses={
        404: {"model": ErrorResponse, "description": "Мероприятие или активная запись не найдены"},
        409: {"model": ErrorResponse, "description": "Мероприятие уже началось (BR-5)"},
    },
    summary="Отменить запись на мероприятие",
)
def cancel_registration(event_id: int, user_id: int, session: SessionDep):
    """Отменяет активную запись студента до начала мероприятия (BR-5), освобождая место."""
    event = get_event_or_404(session, event_id)
    reg = session.scalar(
        select(Registration).where(
            Registration.event_id == event_id,
            Registration.user_id == user_id,
            Registration.status == "active",
        )
    )
    if reg is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Активная запись не найдена")

    if event.starts_at <= datetime.now(timezone.utc):
        raise HTTPException(
            status.HTTP_409_CONFLICT, "Нельзя отменить запись: мероприятие уже началось"
        )

    reg.status = "cancelled"
    session.commit()
