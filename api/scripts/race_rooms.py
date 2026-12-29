import asyncio
import httpx

BASE_URL = "http://localhost:8000"


async def create_event(client: httpx.AsyncClient, idx: int) -> tuple[int, int, str]:
    payload = {
        "title": f"Параллельная лекция #{idx}",
        "description": "Тест гонки за аудиторию",
        "club_id": 1,
        "room_id": 1,
        "starts_at": "2026-12-10T18:00:00+07:00",
        "ends_at": "2026-12-10T20:00:00+07:00",
        "capacity": 20,
    }
    resp = await client.post(f"{BASE_URL}/api/events", json=payload)
    return idx, resp.status_code, resp.text


async def main() -> None:
    async with httpx.AsyncClient() as client:
        tasks = [create_event(client, i) for i in range(1, 4)]
        results = await asyncio.gather(*tasks)

    for idx, status_code, body in sorted(results):
        print(f"Запрос #{idx}: status={status_code} | {body}")


if __name__ == "__main__":
    asyncio.run(main())
