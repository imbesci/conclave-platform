"""What people who only have Conclave open cost the database.

    PG=postgresql://postgres@localhost:5432
    R="uv run --no-project --with psycopg[binary] --with httpx --with websockets python load/open_pages.py"
    $R seed --db $PG/load_app --people 800          # into a freshly migrated database (conclave-db migrate)
    $R run  --db $PG/load_app --pages 800 --edge http://localhost:8180

``run`` opens pages as the web app does (its two live connections, and what it asks for again and again) against an edge
with dev sign-in, waits until they have settled, and counts the database's transactions and statements for a while. What
the services do on their own is measured first and taken off. The times below follow web/src/app in conclave-edge; change them together.
Pages do some things only every five minutes, hence the long wait before the count. Not counted: with Entra sign-in, each
person's groups are also looked up again about once a minute. It needs `pg_stat_statements` for the statements. Never point it at a database anybody uses: `seed` writes to it.
"""

from __future__ import annotations

import argparse
import asyncio
import contextlib
import json
import multiprocessing
import random
import statistics
import time
from collections import Counter as Counts

import httpx
import psycopg
import websockets

ROOMS = "/api/spaces"
PENDING = ["/api/approvals", "/api/feature-requests/count", "/api/calculator-promotions/count"]
MODELS = "/api/models"
EACH = 100


def seed(a: argparse.Namespace) -> None:
    n = a.people
    with psycopg.connect(a.db) as conn:
        if conn.execute("select 1 from principal where not is_service limit 1").fetchone():
            raise SystemExit("this database already has people in it; use a new one")
        conn.execute("set local session_replication_role = replica")
        run = lambda sql: conn.execute(sql.replace(":n", str(n)))
        run("insert into acg_group select 'g'||i, 'Group '||i from generate_series(0, 39) i")
        run(
            "insert into principal (principal_id, display_name) select 'p'||i, 'Person '||i from generate_series(0, :n - 1) i"
        )
        run(
            "insert into principal_group select 'p'||i, 'g'||((i + k * 7) % 40) from generate_series(0, :n - 1) i, generate_series(0, 4) k on conflict do nothing"
        )
        run(
            "insert into label (any_of) select array['g'||(i % 40), 'user:p'||i] from generate_series(1, 3000) i"
        )
        run(
            "insert into agent_definition (role, version, tools) values ('lead', 1, '{}') on conflict do nothing"
        )
        run(
            "insert into space (space_id, kind, name, created_by, current_epoch) select 'big'||i, 'division', 'Division '||i, 'p0', 1 from generate_series(0, (:n - 1) / 160) i"
        )
        run(
            "insert into space (space_id, kind, name, created_by, current_epoch) select 'room'||i, 'private', 'Room '||i, 'p'||(i * 2), 1 from generate_series(0, :n / 2 - 1) i"
        )
        run(
            "insert into space (space_id, kind, name, created_by, current_epoch) select 'own'||i||'_'||k, 'personal', 'Session '||k, 'p'||i, 1 from generate_series(0, :n - 1) i, generate_series(0, 2) k"
        )
        run("insert into space_member select 'big'||(i / 160), 'p'||i, 1 from generate_series(0, :n - 1) i")
        run(
            "insert into space_member select 'room'||i, 'p'||((i * 2 + k * 13) % :n), 1 from generate_series(0, :n / 2 - 1) i, generate_series(0, 7) k on conflict do nothing"
        )
        run(
            "insert into space_member select 'own'||i||'_'||k, 'p'||i, 1 from generate_series(0, :n - 1) i, generate_series(0, 2) k"
        )
        run(
            "insert into epoch (space_id, epoch, participants, audience, permitted_label_ids, plabels_hash) select space_id, 1, array(select principal_id from space_member m where m.space_id = s.space_id), '[]', '{}', '' from space s"
        )
        run("""insert into task (task_id, space_id, epoch, requested_by, agent_role, agent_version, root_task_id, scope, status, created_at, ended_at)
               select 't_'||s.space_id||'_'||k, s.space_id, 1, s.created_by, 'lead', 1, 't_'||s.space_id||'_'||k, '{}', 'done', now() - k * interval '1 hour', now()
               from space s, generate_series(1, 30) k""")
        run("""insert into message (message_id, space_id, epoch, author, kind, body, created_at, label_ids)
               select 'm_'||s.space_id||'_'||k, s.space_id, 1, case when k % 2 = 0 then 'agent:lead' else s.created_by end,
                      case when k % 2 = 0 then 'agent' else 'chat' end, jsonb_build_object('text', repeat('Some words of an answer. ', 12)),
                      now() - k * interval '20 minutes', '{}'
               from space s, lateral generate_series(1, case s.kind when 'division' then 2000 when 'private' then 200 else 30 end) k""")
        conn.commit()
    with psycopg.connect(a.db, autocommit=True) as conn:
        conn.execute("create extension if not exists pg_stat_statements")
        conn.execute("vacuum analyze")
        print(
            {
                t: conn.execute(f"select count(*) from {t}").fetchone()[0]
                for t in ("principal", "space", "space_member", "message", "task")
            }
        )


class Counter:
    """Transactions and statements of one database. This connection's own are few enough to ignore."""

    def __init__(self, db: str) -> None:
        self.conn = psycopg.connect(db, autocommit=True)

    def read(self) -> tuple[float, int, int, float]:
        self.conn.execute("select pg_stat_clear_snapshot()")
        tx = self.conn.execute(
            "select xact_commit + xact_rollback from pg_stat_database where datname = current_database()"
        ).fetchone()[0]
        q = "from pg_stat_statements where dbid = (select oid from pg_database where datname = current_database())"
        calls, ms = self.conn.execute(
            f"select coalesce(sum(calls), 0), coalesce(sum(total_exec_time), 0) {q}"
        ).fetchone()
        return time.monotonic(), int(tx), int(calls), float(ms)

    def top(self) -> list[tuple]:
        return self.conn.execute(
            """select calls, round(mean_exec_time::numeric, 2), round(total_exec_time::numeric), left(regexp_replace(query, '\\s+', ' ', 'g'), 150)
               from pg_stat_statements where dbid = (select oid from pg_database where datname = current_database())
               order by total_exec_time desc limit 12"""
        ).fetchall()

    def reset(self) -> None:
        self.conn.execute("select pg_stat_statements_reset()")


class Page:
    def __init__(
        self, i: int, a: argparse.Namespace, http: httpx.AsyncClient, asked: list, lost: list, count
    ) -> None:
        i %= a.people
        self.who, self.a, self.http, self.asked, self.lost = f"p{i}", a, http, asked, lost
        self.room = (
            f"big{i // 160}"
            if i % 4 == 0
            else f"room{(i // 2) % (a.people // 2)}"
            if i % 2 == 0
            else f"own{i}_0"
        )
        self.open = count
        self.telling: asyncio.Task | None = None
        self.asked_at = 0.0
        self.pending_at = 0.0
        self.pending: asyncio.Task | None = None

    async def get(self, path: str) -> None:
        t = time.monotonic()
        try:
            r = await self.http.get(self.a.edge + path, headers={"x-conclave-user": self.who})
            good = r.status_code < 400
        except httpx.HTTPError:
            good = False
        self.asked.append((time.monotonic(), path, time.monotonic() - t, good))

    async def told(self) -> None:
        """What App.tsx does when the live connection says that the list of rooms changed: soon, and once for several."""
        await asyncio.sleep(max(self.asked_at + 3 - time.monotonic(), 0) + random.random())
        self.telling, self.asked_at = None, time.monotonic()
        await self.get(ROOMS)

    async def told_pending(self) -> None:
        await asyncio.sleep(max(self.pending_at + 3 - time.monotonic(), 0) + random.random())
        self.pending, self.pending_at = None, time.monotonic()
        await asyncio.gather(*(self.get(p) for p in PENDING))

    async def write(self) -> None:
        """Somebody writes in the room they have open, ``--messages`` times a minute over all pages."""
        while True:
            await asyncio.sleep(random.expovariate(self.a.messages / 60 / self.a.pages))
            await self.http.post(
                f"{self.a.edge}/api/spaces/{self.room}/messages",
                headers={"x-conclave-user": self.who},
                json={"text": "Load"},
            )

    async def every(self, seconds: float, *paths: str) -> None:
        await asyncio.sleep(random.random() * seconds)
        while True:
            await asyncio.gather(*(self.get(p) for p in paths))
            await asyncio.sleep(seconds)

    @contextlib.asynccontextmanager
    async def counted(self):
        with self.open.get_lock():
            self.open.value += 1
        try:
            yield
        finally:
            with self.open.get_lock():
                self.open.value -= 1

    async def listen(self, path: str) -> None:
        url = self.a.edge.replace("http", "ws", 1) + f"{path}?as={self.who}"
        while True:
            try:
                async with (
                    websockets.connect(url, max_size=None, open_timeout=120, ping_interval=None) as ws,
                    self.counted(),
                ):
                    async for raw in ws:
                        what = set(json.loads(raw).get("what") or [])
                        if what & {"rooms", "all"} and self.telling is None:
                            self.telling = asyncio.create_task(self.told())
                        if what & {"pending", "notifications", "all"} and self.pending is None:
                            self.pending = asyncio.create_task(self.told_pending())
            except (OSError, websockets.WebSocketException, TimeoutError):
                pass
            self.lost.append(time.monotonic())
            await asyncio.sleep(2)

    async def run(self) -> None:
        await asyncio.sleep(random.random() * self.a.ramp)
        await asyncio.gather(
            self.listen("/api/me/live"),
            self.listen(f"/api/spaces/{self.room}/live"),
            self.every(self.a.rooms_every, ROOMS),
            self.every(self.a.pending_every, MODELS, *PENDING),
            *([self.write()] if self.a.messages else []),
        )


def browse(a: argparse.Namespace, first: int, last: int, stop, out, count) -> None:
    """Some of the pages, in a process of their own: one process with all of them is slower than what it measures."""
    asked: list = []
    lost: list = []

    async def go() -> None:
        async with httpx.AsyncClient(
            timeout=60, limits=httpx.Limits(max_connections=200, keepalive_expiry=4)
        ) as http:
            tasks = [
                asyncio.create_task(Page(i, a, http, asked, lost, count).run()) for i in range(first, last)
            ]
            await asyncio.to_thread(stop.wait)
            for t in tasks:
                t.cancel()
            await asyncio.gather(*tasks, return_exceptions=True)
            for t in asyncio.all_tasks() - {asyncio.current_task()}:
                t.cancel()

    asyncio.run(go())
    out.put((asked, lost))


def measure(a: argparse.Namespace) -> None:
    c = Counter(a.db)

    def rate(seconds: float) -> tuple[float, float, float]:
        t0, x0, q0, m0 = c.read()
        time.sleep(seconds)
        t1, x1, q1, m1 = c.read()
        d = t1 - t0
        return (x1 - x0) / d, (q1 - q0) / d, (m1 - m0) / d / 10

    alone = rate(a.seconds)
    print(
        f"no pages : {alone[0]:7.1f} transactions/s {alone[1]:8.1f} statements/s  {alone[2]:5.1f}% of one database core",
        flush=True,
    )
    stop, out, count = multiprocessing.Event(), multiprocessing.Queue(), multiprocessing.Value("i", 0)
    workers = [
        multiprocessing.Process(target=browse, args=(a, i, min(i + EACH, a.pages), stop, out, count))
        for i in range(0, a.pages, EACH)
    ]
    for w in workers:
        w.start()
    time.sleep(a.ramp + a.settle)
    if count.value < 2 * a.pages:
        print(
            f"WARNING: only {count.value} of {2 * a.pages} live connections are open, so what follows is too low"
        )
    c.reset()
    began = time.monotonic()
    busy = rate(a.seconds)
    ended, top = time.monotonic(), c.top()
    stop.set()
    asked, lost = [], []
    for _ in workers:
        x, y = out.get()
        asked += [r for r in x if began <= r[0] <= ended]
        lost += [t for t in y if began <= t <= ended]
    for w in workers:
        w.join()
    took = sorted(r[2] for r in asked if r[1] == ROOMS)
    print(
        f"{a.pages:4d} pages: {busy[0]:7.1f} transactions/s {busy[1]:8.1f} statements/s  {busy[2]:5.1f}% of one database core"
    )
    print(f"pages add: {busy[0] - alone[0]:7.1f} transactions/s {busy[1] - alone[1]:8.1f} statements/s")
    if len(took) > 1:
        print(
            f"room list: {statistics.median(took) * 1000:.0f} ms usually, {took[int(len(took) * 0.95)] * 1000:.0f} ms for the slowest 5% ({len(took)} asked)"
        )
    failed = Counts(r[1] for r in asked if not r[3])
    print(f"live connections lost: {len(lost)}, requests failed: {dict(failed) or 0} of {len(asked)}")
    for calls, mean, total, query in top:
        print(f"  {calls:7d} x {mean!s:>8} ms = {total!s:>8} ms  {query}")


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    s = sub.add_parser("seed")
    r = sub.add_parser("run")
    for p in (s, r):
        p.add_argument("--db", required=True)
        p.add_argument("--people", type=int, default=800)
    r.add_argument("--edge", default="http://localhost:8180")
    r.add_argument("--pages", type=int, default=800)
    r.add_argument("--seconds", type=float, default=60)
    r.add_argument("--ramp", type=float, default=60)
    r.add_argument("--settle", type=float, default=360)
    r.add_argument("--rooms-every", type=float, default=66)
    r.add_argument("--pending-every", type=float, default=300)
    r.add_argument("--messages", type=float, default=0, help="written a minute, over all pages")
    args = ap.parse_args()
    seed(args) if args.cmd == "seed" else measure(args)
