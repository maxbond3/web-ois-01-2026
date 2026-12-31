import asyncio
import json
import logging
from collections import defaultdict
from dataclasses import dataclass, field

import psycopg
from sqlalchemy import func, make_url, select
from sqlalchemy.orm import Session

from app.db import DATABASE_URL
from app.models import FREE_SEATS, Event

CHANNEL = "seats"
logger = logging.getLogger("app.live")

LISTEN_DSN = make_url(DATABASE_URL).set(drivername="postgresql").render_as_string(hide_password=False)


def notify_seats(session: Session, event_id: int, status: str | None = None) -> None:
    if status is not None and status != "published":
        free = 0
    else:
        free = session.scalar(select(FREE_SEATS).where(Event.id == event_id))
    data: dict[str, int | str | None] = {"event_id": event_id, "free_seats": free}
    if status is not None:
        data["status"] = status
    payload = json.dumps(data)
    session.execute(select(func.pg_notify(CHANNEL, payload)))


def seats_snapshot(session: Session) -> list[dict]:
    rows = session.execute(
        select(Event.id, FREE_SEATS).where(Event.status == "published", Event.starts_at > func.now())
    ).all()
    return [{"event_id": event_id, "free_seats": free} for event_id, free in rows]


@dataclass(eq=False)
class Subscription:
    queue: asyncio.Queue[str] = field(default_factory=lambda: asyncio.Queue(maxsize=100))
    dropped: bool = False


class SeatsHub:
    def __init__(self) -> None:
        self._subscriptions: set[Subscription] = set()

    @property
    def size(self) -> int:
        return len(self._subscriptions)

    def subscribe(self) -> Subscription:
        subscription = Subscription()
        self._subscriptions.add(subscription)
        return subscription

    def unsubscribe(self, subscription: Subscription) -> None:
        self._subscriptions.discard(subscription)

    def publish(self, payload: str) -> None:
        for subscription in list(self._subscriptions):
            try:
                subscription.queue.put_nowait(payload)
            except asyncio.QueueFull:
                subscription.dropped = True
                self._subscriptions.discard(subscription)

    async def listen(self) -> None:
        """Одно соединение LISTEN на весь процесс. Оборвалось — через 2 секунды заново."""
        while True:
            try:
                async with await psycopg.AsyncConnection.connect(LISTEN_DSN, autocommit=True) as conn:
                    await conn.execute(f"LISTEN {CHANNEL}")
                    logger.info("live: слушаю канал %s", CHANNEL)
                    async for notify in conn.notifies():
                        self.publish(notify.payload)
            except psycopg.OperationalError as exc:
                logger.warning("live: нет соединения с базой (%s), повтор через 2 с", exc)
                await asyncio.sleep(2)


class ViewersHub:
    def __init__(self) -> None:
        self._by_event: dict[int, set[Subscription]] = defaultdict(set)

    def _broadcast(self, event_id: int) -> None:
        subs = self._by_event.get(event_id)
        if not subs:
            return
        payload = json.dumps({"event_id": event_id, "viewers": len(subs)})
        for sub in list(subs):
            try:
                sub.queue.put_nowait(payload)
            except asyncio.QueueFull:
                sub.dropped = True
                subs.discard(sub)

    def subscribe(self, event_id: int) -> Subscription:
        sub = Subscription()
        self._by_event[event_id].add(sub)
        self._broadcast(event_id)
        return sub

    def unsubscribe(self, event_id: int, sub: Subscription) -> None:
        subs = self._by_event.get(event_id)
        if subs is None:
            return
        subs.discard(sub)
        if not subs:
            self._by_event.pop(event_id, None)
        else:
            self._broadcast(event_id)


hub = SeatsHub()
viewers_hub = ViewersHub()
