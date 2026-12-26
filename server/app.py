"""SimMC coordinate tracker backend.

Receives positions from the PCL plugin (POST /api/position), stores them in
SQLite, and pushes updates to web viewers over WebSocket (/ws).
"""
from __future__ import annotations

import asyncio
import hashlib
import hmac
import html
import json
from datetime import datetime, timedelta
import os
import sqlite3
import time
from collections import defaultdict, deque
from contextlib import asynccontextmanager
from http.cookies import SimpleCookie
from pathlib import Path
from typing import Optional

from fastapi import FastAPI, Header, Request, WebSocket, WebSocketDisconnect
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

BASE_DIR = Path(__file__).resolve().parent
WEB_DIR = BASE_DIR / "web"
MAP_DIR = BASE_DIR / "mapdata"
DATA_DIR = BASE_DIR / "data"
DB_PATH = DATA_DIR / "positions.db"
LAYER_PREFS_PATH = DATA_DIR / "layer-prefs.json"
BLOCKED_PATH = DATA_DIR / "blocked-users.json"
ADMIN_TOKEN_PATH = DATA_DIR / "admin-token.txt"
AUTH_DB_PATH = DATA_DIR / "auth-db.json"
SESSION_COOKIE = "simmc_session"
_member_cache: dict[str, tuple[float, float, Optional[dict]]] = {}
_auth_db_cache: Optional[dict] = None
SESSION_CACHE_TTL = 3.0
SESSION_STALE_TTL = 45.0


def _load_auth_db() -> dict:
    global _auth_db_cache
    if _auth_db_cache is not None:
        return _auth_db_cache
    cfg = {
        "host": os.environ.get("AUTH_DB_HOST", "127.0.0.1"),
        "port": int(os.environ.get("AUTH_DB_PORT", "3306")),
        "user": os.environ.get("AUTH_DB_USER", "simmc"),
        "password": os.environ.get("AUTH_DB_PASSWORD", ""),
        "database": os.environ.get("AUTH_DB_NAME", "simmc_auth"),
    }
    if AUTH_DB_PATH.exists():
        try:
            doc = json.loads(AUTH_DB_PATH.read_text(encoding="utf-8"))
            for k in ("host", "port", "user", "password", "database"):
                if k in doc:
                    cfg[k] = doc[k]
            cfg["port"] = int(cfg["port"])
        except Exception:
            pass
    _auth_db_cache = cfg
    return cfg


def session_user(cookie_header: Optional[str]) -> Optional[dict]:
    if not cookie_header:
        return None
    try:
        jar = SimpleCookie()
        jar.load(cookie_header)
        morsel = jar.get(SESSION_COOKIE)
        token = morsel.value if morsel else ""
    except Exception:
        return None
    if not token or len(token) > 200:
        return None
    token_hash = hashlib.sha256(token.encode("utf-8")).hexdigest()
    now = time.time()
    cached = _member_cache.get(token_hash)
    if cached and cached[0] > now:
        return cached[2]
    user = None
    try:
        import pymysql
        from pymysql.cursors import DictCursor
        cfg = _load_auth_db()
        conn = pymysql.connect(
            host=cfg["host"], port=cfg["port"], user=cfg["user"], password=cfg["password"],
            database=cfg["database"], charset="utf8mb4", cursorclass=DictCursor,
            autocommit=True, connect_timeout=2, read_timeout=3, write_timeout=3,
        )
        try:
            with conn.cursor() as cur:
                cur.execute(
                    "SELECT u.id, u.username, u.role, u.can_view_coords, u.can_manage, u.disabled "
                    "FROM sessions s JOIN users u ON u.id = s.user_id "
                    "WHERE s.token_hash = %s AND s.expires_at > NOW()",
                    (token_hash,),
                )
                row = cur.fetchone()
                user = dict(row) if row else None
        finally:
            conn.close()
    except Exception:
        # DB slow/unavailable: keep the last known session briefly so a brief
        # stall does not blank every player dot or freeze the map.
        if cached and cached[1] > now:
            return cached[2]
        return None
    if len(_member_cache) > 2048:
        for key in [k for k, v in _member_cache.items() if v[1] <= now]:
            _member_cache.pop(key, None)
        if len(_member_cache) > 2048:
            _member_cache.clear()
    _member_cache[token_hash] = (now + SESSION_CACHE_TTL, now + SESSION_STALE_TTL, user)
    return user


def is_member(cookie_header: Optional[str]) -> bool:
    user = session_user(cookie_header)
    return bool(user and not user.get("disabled") and user.get("can_view_coords"))


async def is_member_async(cookie_header: Optional[str]) -> bool:
    # Run the MySQL lookup in a worker thread; a slow DB must never block the
    # asyncio event loop (otherwise /ws and every request freeze together).
    return await asyncio.to_thread(is_member, cookie_header)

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


class LayerPrefsIn(BaseModel):
    prefs: dict[str, bool] = Field(default_factory=dict)


class UserAction(BaseModel):
    user_id: str = Field(min_length=1, max_length=64)


class ClearAllIn(BaseModel):
    block_existing: bool = True


def load_blocked() -> set[str]:
    try:
        if BLOCKED_PATH.exists():
            data = json.loads(BLOCKED_PATH.read_text(encoding="utf-8"))
            if isinstance(data, list):
                return {str(x) for x in data if str(x).strip()}
    except Exception as exc:  # noqa: BLE001
        print("[blocked] load failed:", exc)
    return set()


def save_blocked(users: set[str]) -> None:
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    tmp = BLOCKED_PATH.with_suffix(".json.tmp")
    tmp.write_text(json.dumps(sorted(users), ensure_ascii=False, indent=1), encoding="utf-8")
    tmp.replace(BLOCKED_PATH)


def load_admin_token() -> str:
    token = os.environ.get("ADMIN_TOKEN", "").strip()
    if token:
        return token
    try:
        if ADMIN_TOKEN_PATH.exists():
            return ADMIN_TOKEN_PATH.read_text(encoding="utf-8").strip()
    except Exception:  # noqa: BLE001
        pass
    return ""


def load_layer_prefs() -> dict[str, bool]:
    try:
        if LAYER_PREFS_PATH.exists():
            data = json.loads(LAYER_PREFS_PATH.read_text(encoding="utf-8"))
            if isinstance(data, dict):
                return {str(k): bool(v) for k, v in data.items()}
    except Exception as exc:  # noqa: BLE001
        print("[layer-prefs] load failed:", exc)
    return {}


def save_layer_prefs(prefs: dict[str, bool]) -> None:
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    text = json.dumps(prefs, ensure_ascii=False, indent=1)
    tmp = LAYER_PREFS_PATH.with_suffix(".json.tmp")
    tmp.write_text(text, encoding="utf-8")
    tmp.replace(LAYER_PREFS_PATH)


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

    def delete_user(self, user_id: str) -> int:
        self.latest.pop(user_id, None)
        self.history.pop(user_id, None)
        cur = self._conn.execute("DELETE FROM positions WHERE user_id=?", (user_id,))
        self._conn.commit()
        return cur.rowcount

    def all_user_ids(self) -> set[str]:
        ids = set(self.latest.keys()) | set(self.history.keys())
        try:
            cur = self._conn.execute("SELECT DISTINCT user_id FROM positions")
            ids.update(row[0] for row in cur.fetchall())
        except Exception:
            pass
        return {x for x in ids if x}

    def clear_all(self) -> int:
        self.latest.clear()
        self.history.clear()
        cur = self._conn.execute("DELETE FROM positions")
        self._conn.commit()
        return cur.rowcount

    def snapshot(self) -> dict:
        # Only the latest position per user is needed by the web map (no trails).
        return {
            "type": "snapshot",
            "latest": list(self.latest.values()),
            "ts": now_ms(),
        }


store = Store()
layer_prefs: dict[str, bool] = {}
blocked_users: set[str] = set()
admin_token: str = ""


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
        if not targets:
            return

        async def _send(ws: WebSocket) -> Optional[WebSocket]:
            try:
                # A single stalled client must not freeze updates for everyone.
                await asyncio.wait_for(ws.send_text(text), timeout=2.0)
                return None
            except Exception:
                return ws

        results = await asyncio.gather(*(_send(ws) for ws in targets), return_exceptions=True)
        dead = [r for r in results if r is not None]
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


CLEAR_INTERVAL_HOURS = 2


def next_clear_time(now: Optional[datetime] = None) -> datetime:
    base = now or datetime.now()
    nxt = base.replace(minute=0, second=0, microsecond=0) + timedelta(hours=1)
    while nxt.hour % CLEAR_INTERVAL_HOURS != 0:
        nxt += timedelta(hours=1)
    return nxt


async def auto_clear_loop() -> None:
    while True:
        nxt = next_clear_time()
        delay = max(1.0, (nxt - datetime.now()).total_seconds())
        print(f"[auto-clear] next clear at {nxt:%Y-%m-%d %H:%M:%S}", flush=True)
        await asyncio.sleep(delay)
        rows = store.clear_all()
        await hub.broadcast({"type": "clear-all"})
        print(f"[auto-clear] cleared {rows} position rows at {datetime.now():%Y-%m-%d %H:%M:%S}", flush=True)


@asynccontextmanager
async def lifespan(app: FastAPI):
    global layer_prefs, blocked_users, admin_token
    store.init()
    layer_prefs = load_layer_prefs()
    blocked_users = load_blocked()
    admin_token = load_admin_token()
    task = asyncio.create_task(heartbeat())
    clear_task = asyncio.create_task(auto_clear_loop())
    try:
        yield
    finally:
        task.cancel()
        clear_task.cancel()


app = FastAPI(title="SimMC Coordinate Tracker", lifespan=lifespan)


@app.get("/api/health")
async def health():
    return {"ok": True, "users": len(store.latest), "ts": now_ms()}


@app.get("/api/layer-prefs")
async def get_layer_prefs():
    return {"prefs": layer_prefs}


@app.post("/api/layer-prefs")
async def post_layer_prefs(body: LayerPrefsIn):
    global layer_prefs
    cleaned = {}
    for k, v in (body.prefs or {}).items():
        key = str(k).strip()
        if not key or len(key) > 64:
            continue
        cleaned[key] = bool(v)
    layer_prefs = cleaned
    save_layer_prefs(layer_prefs)
    await hub.broadcast({"type": "layer-prefs", "prefs": layer_prefs})
    return {"ok": True, "prefs": layer_prefs}


def admin_ok(token: Optional[str]) -> bool:
    if not admin_token or not token:
        return False
    return hmac.compare_digest(str(token), admin_token)


@app.get("/api/admin/blocked")
async def admin_blocked(x_admin_token: Optional[str] = Header(default=None, alias="X-Admin-Token")):
    if not admin_ok(x_admin_token):
        return JSONResponse({"ok": False, "error": "forbidden"}, status_code=403)
    return {"ok": True, "blocked": sorted(blocked_users)}


@app.post("/api/admin/delete-user")
async def admin_delete_user(body: UserAction,
                            x_admin_token: Optional[str] = Header(default=None, alias="X-Admin-Token")):
    global blocked_users
    if not admin_ok(x_admin_token):
        return JSONResponse({"ok": False, "error": "forbidden"}, status_code=403)
    uid = body.user_id.strip()
    if not uid:
        return JSONResponse({"ok": False, "error": "empty user_id"}, status_code=400)
    rows = store.delete_user(uid)
    blocked_users.add(uid)
    save_blocked(blocked_users)
    await hub.broadcast({"type": "remove-user", "user_id": uid})
    return {"ok": True, "user_id": uid, "rows": rows, "blocked": sorted(blocked_users)}


@app.post("/api/admin/clear-all")
async def admin_clear_all(body: ClearAllIn,
                          x_admin_token: Optional[str] = Header(default=None, alias="X-Admin-Token")):
    global blocked_users
    if not admin_ok(x_admin_token):
        return JSONResponse({"ok": False, "error": "forbidden"}, status_code=403)
    existing = store.all_user_ids()
    rows = store.clear_all()
    blocked_added = []
    if body.block_existing:
        for uid in existing:
            if uid not in blocked_users:
                blocked_users.add(uid)
                blocked_added.append(uid)
        if blocked_added:
            save_blocked(blocked_users)
    await hub.broadcast({"type": "clear-all"})
    return {"ok": True, "rows": rows, "blocked_added": blocked_added, "blocked": sorted(blocked_users)}


@app.post("/api/admin/unblock-user")
async def admin_unblock_user(body: UserAction,
                             x_admin_token: Optional[str] = Header(default=None, alias="X-Admin-Token")):
    global blocked_users
    if not admin_ok(x_admin_token):
        return JSONResponse({"ok": False, "error": "forbidden"}, status_code=403)
    uid = body.user_id.strip()
    blocked_users.discard(uid)
    save_blocked(blocked_users)
    return {"ok": True, "blocked": sorted(blocked_users)}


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
    if p.user_id in blocked_users:
        # deleted users stay ignored until explicitly unblocked
        return {"ok": True, "ignored": True}
    if abs(p.x) > MAX_COORD or abs(p.z) > MAX_COORD:
        return JSONResponse({"ok": False, "error": "coordinate out of range"}, status_code=400)
    if p.y is not None and abs(p.y) > MAX_COORD:
        return JSONResponse({"ok": False, "error": "coordinate out of range"}, status_code=400)
    item = store.add(p)
    await hub.broadcast({"type": "update", "user": item})
    return {"ok": True, "user_id": item["user_id"]}


@app.websocket("/ws")
async def websocket_endpoint(ws: WebSocket):
    cookie = ws.headers.get("cookie")
    if not await is_member_async(cookie):
        await ws.accept()
        await ws.close(code=4403)
        return
    await ws.accept()
    await hub.add(ws)
    try:
        snapshot = json.dumps(store.snapshot(), ensure_ascii=False, separators=(",", ":"))
        await asyncio.wait_for(ws.send_text(snapshot), timeout=3.0)
        while True:
            try:
                await asyncio.wait_for(ws.receive_text(), timeout=15)
            except asyncio.TimeoutError:
                # periodically re-check permission so revocation cuts off an open stream
                if not await is_member_async(cookie):
                    await ws.close(code=4403)
                    break
    except WebSocketDisconnect:
        pass
    except Exception:
        pass
    finally:
        await hub.remove(ws)


@app.get("/tiles/players.json")
async def squaremap_players(request: Request):
    """Serve tracked players in the squaremap players.json schema (members/admins only)."""
    if not await is_member_async(request.headers.get("cookie")):
        return {"max": 0, "players": []}
    players = []
    for item in list(store.latest.values()):
        uid = str(item.get("user_id") or "").strip()
        if not uid:
            continue
        uuid = hashlib.md5(uid.encode("utf-8")).hexdigest()
        players.append({
            "name": uid,
            "uuid": uuid,
            "world": "minecraft_overworld",
            "display_name": html.escape(uid),
            "x": item.get("x", 0),
            "y": item.get("y") if item.get("y") is not None else 0,
            "z": item.get("z", 0),
            "yaw": 0,
            "armor": 0,
            "health": 20,
        })
    return {"max": 1200, "players": players}


if (MAP_DIR / "tiles").is_dir():
    app.mount("/tiles", StaticFiles(directory=str(MAP_DIR / "tiles")), name="tiles")

if WEB_DIR.is_dir():
    app.mount("/", StaticFiles(directory=str(WEB_DIR), html=True), name="web")
