"""Steady load for the demo shop (N0): RATE requests per second, fixed endpoint mix.

Mix: 45% GET /items, 15% POST /items, 25% GET /cache/{key}, 15% GET /price/{id}. Requests are
started on a fixed schedule (open model: a slow server does not slow the arrival rate, as with
real users), each with a 10 s client timeout. Prints one summary line every 30 s to stdout
(not shipped; LogSentinel reads only the shop's own log).
"""

import asyncio
import os
import random
import time
from collections import Counter

import httpx

TARGET = os.environ.get("TARGET", "http://app:8080")
RATE = float(os.environ.get("RATE", "20"))
SEED = int(os.environ.get("SEED", "0"))


async def one(client: httpx.AsyncClient, rnd: random.Random, stats: Counter) -> None:
    r = rnd.random()
    try:
        if r < 0.45:
            resp = await client.get("/items")
        elif r < 0.60:
            resp = await client.post(
                "/items",
                json={"name": f"n{rnd.randint(1, 10**6)}", "price": round(rnd.uniform(1, 50), 2)},
            )
        elif r < 0.85:
            resp = await client.get(f"/cache/{rnd.randint(1, 300)}")
        else:
            resp = await client.get(f"/price/{rnd.randint(1, 2000)}")
        stats[resp.status_code // 100 * 100] += 1
    except httpx.HTTPError as exc:
        stats[type(exc).__name__] += 1


async def main() -> None:
    rnd = random.Random(SEED)
    stats: Counter = Counter()
    limits = httpx.Limits(max_connections=200, max_keepalive_connections=50)
    async with httpx.AsyncClient(base_url=TARGET, timeout=10.0, limits=limits) as client:
        start, n, last = time.monotonic(), 0, time.monotonic()
        tasks: set[asyncio.Task] = set()
        while True:
            due = start + n / RATE
            await asyncio.sleep(max(0.0, due - time.monotonic()))
            t = asyncio.create_task(one(client, rnd, stats))
            tasks.add(t)
            t.add_done_callback(tasks.discard)
            n += 1
            if time.monotonic() - last >= 30:
                print(f"loadgen sent={n} in_flight={len(tasks)} {dict(stats)}", flush=True)
                stats.clear()
                last = time.monotonic()


if __name__ == "__main__":
    asyncio.run(main())
