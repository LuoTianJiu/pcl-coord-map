"""SimMC coordinate tracker backend.

Receives positions from the PCL plugin (POST /api/position), stores them in
SQLite, and pushes updates to web viewers over WebSocket (/ws).
"""
from __future__ import annotations

import asyncio
import json
import sqlite3
import time
from collections import defaultdict, deque
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Optional

from fastapi import FastAPI, WebSocket, WebSocketDisconnect
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

BASE_DIR = Path(__file__).resolve().parent
WEB_DIR = BASE_DIR / "web"
MAP_DIR = BASE_DIR / "mapdata"
DATA_DIR = BASE_DIR / "data"
DB_PATH = DATA_DIR / "positions.db"

MAX_COORD = 30_000_000
HISTORY_PER_USER = 2000
PRUNE_DAYS = 7


class PositionIn(BaseModel):
    user_id: str = Field(min_length=1, max_length=64)
    x: int
    y: Optional[int] = None
    z: int
    ts: Optional[int] = None
    raw: Optional[str] = None
    source: Optional[str] = "pcl"


def now_ms() -> int:
    return int(time.time() * 1000)


class Store:
    def __init__(self) -> None:
        self.latest: dict[str, dict] = {}
        self.history: dict[str, deque] = defaultdict(lambda: deque(maxlen=HISTORY_PER_USER))
        self._conn: Optional[sqlite3.Connection] = None
        self._inserts = 0

    def init(self) -> None:
        DATA_DIR.mkdir(parents=True, exist_ok=True)
        self._conn = sqlite3.connect(str(DB_PATH), check_same_thread=False)
        self._conn.execute("PRAGMA journal_mode=WAL")
        self._conn.execute(
            "CREATE TABLE IF NOT EXISTS positions ("
            "id INTEGER PRIMARY KEY AUTOINCREMENT,"
            "user_id TEXT NOT NULL,"
            "x INTEGER NOT NULL,"
            "y INTEGER,"
            "z INTEGER NOT NULL,"
            "ts INTEGER NOT NULL,"
            "raw TEXT,"
            "created INTEGER NOT NULL)"
        )
        self._conn.execute(
            "CREATE INDEX IF NOT EXISTS idx_positions_user_ts ON positions(user_id, ts)"
        )
        self._conn.commit()
        self._prune(force=True)
        self._load_recent()

    def _load_recent(self) -> None:
        cur = self._conn.execute(
            "SELECT user_id, x, y, z, ts, raw FROM positions ORDER BY id DESC LIMIT ?",
            (HISTORY_PER_USER * 5,),
        )
        rows = cur.fetchall()
        for user_id, x, y, z, ts, raw in reversed(rows):
            item = {"user_id": user_id, "x": x, "y": y, "z": z, "ts": ts, "raw": raw}
            self.history[user_id].append(item)
            if user_id not in self.latest or self.latest[user_id]["ts"] <= ts:
                self.latest[user_id] = item

    def _prune(self, force: bool = False) -> None:
        self._inserts += 1
        if not force and self._inserts % 500 != 0:
            return
        cutoff = now_ms() - PRUNE_DAYS * 86400 * 1000
        self._conn.execute("DELETE FROM positions WHERE ts < ?", (cutoff,))
        self._conn.commit()

    def add(self, p: PositionIn) -> dict:
        ts = p.ts if p.ts is not None else now_ms()
        item = {
            "user_id": p.user_id,
            "x": p.x,
            "y": p.y,
            "z": p.z,
            "ts": ts,
            "raw": p.raw,
        }
        try:
            self._conn.execute(
                "INSERT INTO positions(user_id, x, y, z, ts, raw, created) VALUES (?,?,?,?,?,?,?)",
                (p.user_id, p.x, p.y, p.z, ts, p.raw, now_ms()),
            )
            self._conn.commit()
            self._prune()
        except Exception as exc:  # keep the live path working even if disk is unhappy
            print("[store] insert failed:", exc)
        self.latest[p.user_id] = item
        self.history[p.user_id].append(item)
        return item

    def snapshot(self) -> dict:
        # Only the latest position per user is needed by the web map (no trails).
        return {
            "type": "snapshot",
            "latest": list(self.latest.values()),
            "ts": now_ms(),
        }


store = Store()


class ViewerHub:
    def __init__(self) -> None:
        self.clients: set[WebSocket] = set()
        self.lock = asyncio.Lock()

    async def add(self, ws: WebSocket) -> None:
        async with self.lock:
            self.clients.add(ws)

    async def remove(self, ws: WebSocket) -> None:
        async with self.lock:
            self.clients.discard(ws)

    async def broadcast(self, message: dict) -> None:
        text = json.dumps(message, ensure_ascii=False, separators=(",", ":"))
        async with self.lock:
            targets = list(self.clients)
        dead = []
        for ws in targets:
            try:
                await ws.send_text(text)
            except Exception:
                dead.append(ws)
        if dead:
            async with self.lock:
                for ws in dead:
                    self.clients.discard(ws)


hub = ViewerHub()


async def heartbeat() -> None:
    while True:
        await asyncio.sleep(20)
        if hub.clients:
            await hub.broadcast({"type": "ping", "ts": now_ms()})


@asynccontextmanager
async def lifespan(app: FastAPI):
    store.init()
    task = asyncio.create_task(heartbeat())
    try:
        yield
    finally:
        task.cancel()


app = FastAPI(title="SimMC Coordinate Tracker", lifespan=lifespan)


@app.get("/api/health")
async def health():
    return {"ok": True, "users": len(store.latest), "ts": now_ms()}


@app.get("/api/positions")
async def positions():
    return {
        "latest": list(store.latest.values()),
        "history": {uid: list(points)[-500:] for uid, points in store.history.items()},
    }


@app.post("/api/position")
async def post_position(p: PositionIn):
    p.user_id = p.user_id.strip()
    if not p.user_id:
        return JSONResponse({"ok": False, "error": "empty user_id"}, status_code=400)
    if abs(p.x) > MAX_COORD or abs(p.z) > MAX_COORD:
        return JSONResponse({"ok": False, "error": "coordinate out of range"}, status_code=400)
    if p.y is not None and abs(p.y) > MAX_COORD:
        return JSONResponse({"ok": False, "error": "coordinate out of range"}, status_code=400)
    item = store.add(p)
    await hub.broadcast({"type": "update", "user": item})
    return {"ok": True, "user_id": item["user_id"]}


@app.websocket("/ws")
async def websocket_endpoint(ws: WebSocket):
    await ws.accept()
    await hub.add(ws)
    try:
        await ws.send_text(json.dumps(store.snapshot(), ensure_ascii=False, separators=(",", ":")))
        while True:
            await ws.receive_text()
    except WebSocketDisconnect:
        pass
    except Exception:
        pass
    finally:
        await hub.remove(ws)


if (MAP_DIR / "tiles").is_dir():
    app.mount("/tiles", StaticFiles(directory=str(MAP_DIR / "tiles")), name="tiles")

if WEB_DIR.is_dir():
    app.mount("/", StaticFiles(directory=str(WEB_DIR), html=True), name="web")
