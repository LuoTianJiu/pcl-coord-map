#!/usr/bin/env python3
"""SimMC strategic map auth + drawing backend (MySQL).

Served under /auth-api/ by nginx -> 127.0.0.1:44568.
Permissions are stored per user: can_view_coords / can_draw / can_manage / is_owner.
Roles (guest/member/admin) are presets shown in the UI. Guests are silent map-only.
"""
from __future__ import annotations

import base64
import hashlib
import hmac
import json
import math
import os
import re
import secrets
import sys
import threading
import time
from collections import defaultdict, deque
from pathlib import Path
from typing import Any, Optional

from fastapi import FastAPI, HTTPException, Query, Request, Response
from fastapi.responses import JSONResponse
from pydantic import BaseModel

BASE_DIR = Path(__file__).resolve().parent
DATA_DIR = BASE_DIR / "data"
AUTH_DB_PATH = DATA_DIR / "auth-db.json"

COOKIE_NAME = "simmc_session"
SESSION_DAYS = 30
PBKDF2_ITERATIONS = 260_000
USERNAME_RE = re.compile(r"^[A-Za-z0-9_\u4e00-\u9fa5]{2,20}$")
COLOR_RE = re.compile(r"^#[0-9a-fA-F]{6}$")
DRAW_KINDS = ("arrow", "line", "freehand", "emoji", "parcel", "text", "rect")
ROLE_PRESETS = {
    "guest": {"can_view_coords": 0, "can_draw": 0, "can_manage": 0},
    "member": {"can_view_coords": 1, "can_draw": 1, "can_manage": 0},
    "admin": {"can_view_coords": 1, "can_draw": 1, "can_manage": 1},
}
LOGIN_WINDOW_SEC = 300
LOGIN_MAX_FAILS = 10
LOGIN_LOCK_SEC = 300

try:
    import pymysql
    from pymysql.cursors import DictCursor
except Exception:  # pragma: no cover
    pymysql = None
    DictCursor = None


SCHEMA_STATEMENTS = [
    """
    CREATE TABLE IF NOT EXISTS users (
        id INT UNSIGNED AUTO_INCREMENT PRIMARY KEY,
        username VARCHAR(32) NOT NULL,
        password_hash VARCHAR(255) NOT NULL,
        role ENUM('guest', 'member', 'admin') NOT NULL DEFAULT 'guest',
        can_view_coords TINYINT(1) NOT NULL DEFAULT 0,
        can_draw TINYINT(1) NOT NULL DEFAULT 0,
        can_manage TINYINT(1) NOT NULL DEFAULT 0,
        is_owner TINYINT(1) NOT NULL DEFAULT 0,
        disabled TINYINT(1) NOT NULL DEFAULT 0,
        created_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
        updated_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
        last_login_at DATETIME DEFAULT NULL,
        UNIQUE KEY uq_users_username (username)
    ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci
    """,
    """
    CREATE TABLE IF NOT EXISTS sessions (
        token_hash CHAR(64) PRIMARY KEY,
        user_id INT UNSIGNED NOT NULL,
        created_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
        expires_at DATETIME NOT NULL,
        ip VARCHAR(64) DEFAULT NULL,
        user_agent VARCHAR(255) DEFAULT NULL,
        KEY idx_sessions_user (user_id),
        KEY idx_sessions_expires (expires_at),
        CONSTRAINT fk_sessions_user FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE
    ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci
    """,
    """
    CREATE TABLE IF NOT EXISTS drawings (
        id BIGINT UNSIGNED AUTO_INCREMENT PRIMARY KEY,
        user_id INT UNSIGNED DEFAULT NULL,
        username VARCHAR(32) NOT NULL,
        kind ENUM('arrow', 'line', 'freehand', 'emoji', 'parcel', 'text', 'rect') NOT NULL,
        color CHAR(7) NOT NULL DEFAULT '#e53935',
        width TINYINT UNSIGNED NOT NULL DEFAULT 4,
        emoji VARCHAR(16) DEFAULT NULL,
        size SMALLINT UNSIGNED DEFAULT NULL,
        geometry JSON NOT NULL,
        created_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
        KEY idx_drawings_created (created_at),
        KEY idx_drawings_user (user_id),
        CONSTRAINT fk_drawings_user FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE SET NULL
    ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci
    """,
    """
    CREATE TABLE IF NOT EXISTS drawing_logs (
        id BIGINT UNSIGNED AUTO_INCREMENT PRIMARY KEY,
        drawing_id BIGINT UNSIGNED DEFAULT NULL,
        user_id INT UNSIGNED DEFAULT NULL,
        username VARCHAR(32) NOT NULL,
        action ENUM('create', 'delete') NOT NULL,
        kind VARCHAR(16) NOT NULL,
        color CHAR(7) NOT NULL DEFAULT '#e53935',
        geometry JSON NOT NULL,
        created_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
        KEY idx_logs_time (created_at),
        KEY idx_logs_user (user_id)
    ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci
    """,
    """
    CREATE TABLE IF NOT EXISTS admin_logs (
        id BIGINT UNSIGNED AUTO_INCREMENT PRIMARY KEY,
        actor_id INT UNSIGNED DEFAULT NULL,
        actor_username VARCHAR(32) NOT NULL,
        action VARCHAR(32) NOT NULL,
        target_user_id INT UNSIGNED DEFAULT NULL,
        target_username VARCHAR(32) DEFAULT NULL,
        detail VARCHAR(512) DEFAULT NULL,
        ip VARCHAR(64) DEFAULT NULL,
        created_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
        KEY idx_admin_logs_time (created_at),
        KEY idx_admin_logs_actor (actor_id)
    ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci
    """,
    """
    CREATE TABLE IF NOT EXISTS settings (
        k VARCHAR(64) PRIMARY KEY,
        v VARCHAR(255) NOT NULL
    ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci
    """,
]


def load_db_config() -> dict:
    cfg = {
        "host": os.environ.get("AUTH_DB_HOST", "127.0.0.1"),
        "port": int(os.environ.get("AUTH_DB_PORT", "3306")),
        "user": os.environ.get("AUTH_DB_USER", "simmc"),
        "password": os.environ.get("AUTH_DB_PASSWORD", ""),
        "database": os.environ.get("AUTH_DB_NAME", "simmc_auth"),
    }
    try:
        if AUTH_DB_PATH.exists():
            doc = json.loads(AUTH_DB_PATH.read_text(encoding="utf-8"))
            for k in ("host", "port", "user", "password", "database"):
                if k in doc:
                    cfg[k] = doc[k]
            cfg["port"] = int(cfg["port"])
    except Exception as exc:  # noqa: BLE001
        print(f"[auth] bad auth-db.json: {exc}", flush=True)
    return cfg


def db_conn():
    if pymysql is None:
        raise RuntimeError("pymysql is not installed")
    cfg = load_db_config()
    return pymysql.connect(
        host=cfg["host"], port=cfg["port"], user=cfg["user"], password=cfg["password"],
        database=cfg["database"], charset="utf8mb4", cursorclass=DictCursor,
        autocommit=False, connect_timeout=5, read_timeout=10, write_timeout=10,
    )


def ensure_schema() -> None:
    conn = db_conn()
    try:
        with conn.cursor() as cur:
            for stmt in SCHEMA_STATEMENTS:
                cur.execute(stmt)
            cur.execute("SHOW COLUMNS FROM users")
            cols = {row.get("Field") for row in cur.fetchall()}
            adds = [
                ("can_view_coords", "ALTER TABLE users ADD COLUMN can_view_coords TINYINT(1) NOT NULL DEFAULT 0 AFTER role"),
                ("can_draw", "ALTER TABLE users ADD COLUMN can_draw TINYINT(1) NOT NULL DEFAULT 0 AFTER can_view_coords"),
                ("can_manage", "ALTER TABLE users ADD COLUMN can_manage TINYINT(1) NOT NULL DEFAULT 0 AFTER can_draw"),
                ("is_owner", "ALTER TABLE users ADD COLUMN is_owner TINYINT(1) NOT NULL DEFAULT 0 AFTER can_manage"),
                ("disabled", "ALTER TABLE users ADD COLUMN disabled TINYINT(1) NOT NULL DEFAULT 0 AFTER is_owner"),
            ]
            newly_added = False
            for name, ddl in adds:
                if name not in cols:
                    cur.execute(ddl)
                    if name == "can_view_coords":
                        newly_added = True
            if newly_added:
                # migrate role-based permissions from older schema
                cur.execute(
                    "UPDATE users SET "
                    "can_view_coords = IF(role IN ('member','admin'), 1, 0), "
                    "can_draw = IF(role IN ('member','admin'), 1, 0), "
                    "can_manage = IF(role = 'admin', 1, 0), "
                    "is_owner = IF(role = 'admin' AND id = (SELECT MIN(id) FROM (SELECT id FROM users WHERE role = 'admin') t), 1, 0)"
                )
            cur.execute("INSERT IGNORE INTO settings(k, v) VALUES ('registration_enabled', '1')")
            cur.execute("SHOW COLUMNS FROM drawings LIKE 'kind'")
            kind_col = cur.fetchone()
            ktype = str(kind_col.get("Type") or "") if kind_col else ""
            if ktype and ("text" not in ktype or "rect" not in ktype):
                cur.execute("ALTER TABLE drawings MODIFY COLUMN kind ENUM('arrow','line','freehand','emoji','parcel','text','rect') NOT NULL")
        conn.commit()
    finally:
        conn.close()


# ---------------------------------------------------------------- security helpers
def sha256_hex(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def hash_password(password: str) -> str:
    salt = secrets.token_bytes(16)
    digest = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt, PBKDF2_ITERATIONS)
    return "pbkdf2_sha256${}${}${}".format(
        PBKDF2_ITERATIONS,
        base64.b64encode(salt).decode("ascii"),
        base64.b64encode(digest).decode("ascii"),
    )


def verify_password(password: str, stored: str) -> bool:
    try:
        algo, iters_s, salt_b64, hash_b64 = stored.split("$")
        if algo != "pbkdf2_sha256":
            return False
        iters = int(iters_s)
        salt = base64.b64decode(salt_b64)
        expected = base64.b64decode(hash_b64)
        digest = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt, iters)
        return hmac.compare_digest(digest, expected)
    except Exception:  # noqa: BLE001
        return False


def password_problem(password: str) -> Optional[str]:
    if len(password) < 8 or len(password) > 72:
        return "密码长度需为 8-72 位"
    if not re.search(r"[A-Za-z]", password) or not re.search(r"\d", password):
        return "密码需同时包含字母和数字"
    return None


# login failure throttle: key = ip|username
_login_fails: dict[str, deque] = defaultdict(deque)
_login_locked: dict[str, float] = {}
_login_lock = threading.Lock()


def login_locked(key: str) -> int:
    now = time.time()
    with _login_lock:
        until = _login_locked.get(key, 0.0)
        if until > now:
            return int(until - now) + 1
        if until:
            _login_locked.pop(key, None)
        return 0


def login_fail(key: str) -> None:
    now = time.time()
    with _login_lock:
        q = _login_fails[key]
        while q and now - q[0] > LOGIN_WINDOW_SEC:
            q.popleft()
        q.append(now)
        if len(q) >= LOGIN_MAX_FAILS:
            _login_locked[key] = now + LOGIN_LOCK_SEC
            q.clear()


def login_success(key: str) -> None:
    with _login_lock:
        _login_fails.pop(key, None)
        _login_locked.pop(key, None)


# ---------------------------------------------------------------- db helpers
USER_COLUMNS = (
    "id, username, role, can_view_coords, can_draw, can_manage, is_owner, disabled, "
    "UNIX_TIMESTAMP(created_at) * 1000 AS created_ms, "
    "UNIX_TIMESTAMP(last_login_at) * 1000 AS last_login_ms"
)
USER_COLUMNS_U = (
    "u.id, u.username, u.role, u.can_view_coords, u.can_draw, u.can_manage, u.is_owner, u.disabled, "
    "UNIX_TIMESTAMP(u.created_at) * 1000 AS created_ms, "
    "UNIX_TIMESTAMP(u.last_login_at) * 1000 AS last_login_ms"
)
DRAW_COLUMNS = (
    "id, user_id, username, kind, color, width, emoji, size, geometry, "
    "UNIX_TIMESTAMP(created_at) * 1000 AS created_ms"
)
LOG_COLUMNS = (
    "id, drawing_id, user_id, username, action, kind, color, geometry, "
    "UNIX_TIMESTAMP(created_at) * 1000 AS created_ms"
)
ADMIN_LOG_COLUMNS = (
    "id, actor_id, actor_username, action, target_user_id, target_username, detail, ip, "
    "UNIX_TIMESTAMP(created_at) * 1000 AS created_ms"
)


def decode_json_col(value: Any) -> Any:
    if isinstance(value, (bytes, bytearray)):
        value = value.decode("utf-8", "ignore")
    if isinstance(value, str):
        try:
            return json.loads(value)
        except Exception:  # noqa: BLE001
            return {}
    return value or {}


def user_public(row: dict) -> dict:
    return {
        "id": row.get("id"),
        "username": row.get("username"),
        "role": row.get("role"),
        "can_view_coords": bool(row.get("can_view_coords")),
        "can_draw": bool(row.get("can_draw")),
        "can_manage": bool(row.get("can_manage")),
        "is_owner": bool(row.get("is_owner")),
        "disabled": bool(row.get("disabled")),
        "created_ms": row.get("created_ms"),
        "last_login_ms": row.get("last_login_ms"),
    }


def drawing_public(row: dict) -> dict:
    return {
        "id": row.get("id"),
        "user_id": row.get("user_id"),
        "username": row.get("username"),
        "kind": row.get("kind"),
        "color": row.get("color"),
        "width": row.get("width"),
        "emoji": row.get("emoji"),
        "size": row.get("size"),
        "geometry": decode_json_col(row.get("geometry")),
        "created_ms": row.get("created_ms"),
    }


def log_public(row: dict) -> dict:
    return {
        "id": row.get("id"),
        "drawing_id": row.get("drawing_id"),
        "user_id": row.get("user_id"),
        "username": row.get("username"),
        "action": row.get("action"),
        "kind": row.get("kind"),
        "color": row.get("color"),
        "geometry": decode_json_col(row.get("geometry")),
        "created_ms": row.get("created_ms"),
    }


def admin_log_public(row: dict) -> dict:
    return dict(row)


def current_user(request: Request) -> Optional[dict]:
    token = request.cookies.get(COOKIE_NAME)
    if not token or len(token) > 200:
        return None
    th = sha256_hex(token)
    conn = db_conn()
    try:
        with conn.cursor() as cur:
            cur.execute(
                f"SELECT {USER_COLUMNS_U} FROM sessions s JOIN users u ON u.id = s.user_id "
                "WHERE s.token_hash = %s AND s.expires_at > NOW()",
                (th,),
            )
            row = cur.fetchone()
            return user_public(row) if row else None
    finally:
        conn.close()


def require_user(request: Request, *, perm: Optional[str] = None) -> dict:
    user = current_user(request)
    if not user:
        raise HTTPException(status_code=401, detail="请先登录")
    if user.get("disabled"):
        raise HTTPException(status_code=403, detail="账号已被禁用")
    if perm and not user.get(perm):
        message = {
            "can_view_coords": "没有查看坐标的权限",
            "can_draw": "仅成员及以上可查看战略板",
            "can_manage": "没有账号管理权限",
        }.get(perm, "权限不足")
        raise HTTPException(status_code=403, detail=message)
    return user


def make_session(conn, user_id: int, request: Request) -> str:
    token = secrets.token_urlsafe(32)
    th = sha256_hex(token)
    ip = (request.client.host if request.client else "")[:64]
    ua = (request.headers.get("user-agent") or "")[:255]
    with conn.cursor() as cur:
        cur.execute(
            "INSERT INTO sessions(token_hash, user_id, expires_at, ip, user_agent) "
            "VALUES (%s, %s, DATE_ADD(NOW(), INTERVAL %s DAY), %s, %s)",
            (th, user_id, SESSION_DAYS, ip, ua),
        )
        # keep sessions bounded per user
        cur.execute(
            "DELETE FROM sessions WHERE user_id = %s AND token_hash NOT IN ("
            "SELECT token_hash FROM (SELECT token_hash FROM sessions WHERE user_id = %s "
            "ORDER BY created_at DESC LIMIT 20) keep_t)",
            (user_id, user_id),
        )
    return token


def drop_user_sessions(conn, user_id: int, keep_hash: Optional[str] = None) -> None:
    with conn.cursor() as cur:
        if keep_hash:
            cur.execute("DELETE FROM sessions WHERE user_id = %s AND token_hash <> %s", (user_id, keep_hash))
        else:
            cur.execute("DELETE FROM sessions WHERE user_id = %s", (user_id,))


def set_session_cookie(response: Response, token: str) -> None:
    response.set_cookie(
        key=COOKIE_NAME, value=token, max_age=SESSION_DAYS * 86400,
        httponly=True, samesite="lax", secure=False, path="/",
    )


def clear_session_cookie(response: Response) -> None:
    response.delete_cookie(COOKIE_NAME, path="/")


def err(status: int, message: str) -> JSONResponse:
    return JSONResponse({"ok": False, "error": message}, status_code=status)


def get_setting(conn, key: str, default: str = "") -> str:
    with conn.cursor() as cur:
        cur.execute("SELECT v FROM settings WHERE k = %s", (key,))
        row = cur.fetchone()
    return str(row["v"]) if row else default


def set_setting(conn, key: str, value: str) -> None:
    with conn.cursor() as cur:
        cur.execute(
            "INSERT INTO settings(k, v) VALUES (%s, %s) ON DUPLICATE KEY UPDATE v = VALUES(v)",
            (key, value),
        )


def audit(conn, actor: dict, action: str, target: Optional[dict], detail: Any, request: Request) -> None:
    text = detail if isinstance(detail, str) else json.dumps(detail, ensure_ascii=False, separators=(",", ":"))
    text = (text or "")[:512]
    ip = (request.client.host if request.client else "")[:64]
    with conn.cursor() as cur:
        cur.execute(
            "INSERT INTO admin_logs(actor_id, actor_username, action, target_user_id, target_username, detail, ip) "
            "VALUES (%s, %s, %s, %s, %s, %s, %s)",
            (actor.get("id"), actor.get("username") or "", action,
             target.get("id") if target else None, target.get("username") if target else None,
             text, ip),
        )


def get_user_row(conn, user_id: int) -> Optional[dict]:
    with conn.cursor() as cur:
        cur.execute(f"SELECT {USER_COLUMNS}, password_hash FROM users WHERE id = %s", (user_id,))
        return cur.fetchone()


# ---------------------------------------------------------------- models
class RegisterIn(BaseModel):
    username: str
    password: str


class LoginIn(BaseModel):
    username: str
    password: str


class PasswordIn(BaseModel):
    old_password: str
    new_password: str


class CreateUserIn(BaseModel):
    username: str
    password: str
    role: str = "guest"
    can_view_coords: Optional[bool] = None
    can_draw: Optional[bool] = None
    can_manage: Optional[bool] = None


class UpdateUserIn(BaseModel):
    user_id: int
    role: Optional[str] = None
    can_view_coords: Optional[bool] = None
    can_draw: Optional[bool] = None
    can_manage: Optional[bool] = None
    disabled: Optional[bool] = None
    password: Optional[str] = None


class UserIdIn(BaseModel):
    user_id: int


class SettingsIn(BaseModel):
    registration_enabled: Optional[bool] = None


# ---------------------------------------------------------------- app
app = FastAPI(title="SimMC Auth", docs_url=None, redoc_url=None, openapi_url=None)


@app.exception_handler(HTTPException)
async def http_exc_handler(request: Request, exc: HTTPException):
    return JSONResponse({"ok": False, "error": str(exc.detail)}, status_code=exc.status_code)


@app.get("/auth-api/health")
def health():
    try:
        conn = db_conn()
        try:
            with conn.cursor() as cur:
                cur.execute("SELECT VERSION() AS v")
                version = cur.fetchone()["v"]
        finally:
            conn.close()
    except Exception as exc:  # noqa: BLE001
        return JSONResponse({"ok": False, "error": str(exc)}, status_code=500)
    return {"ok": True, "mysql": version}


@app.get("/auth-api/nginx-auth")
def nginx_auth(request: Request):
    try:
        user = current_user(request)
    except Exception:  # noqa: BLE001
        return Response(status_code=401)
    if not user or user.get("disabled"):
        return Response(status_code=401)
    return Response(status_code=204)


@app.get("/auth-api/me")
def me(request: Request):
    user = current_user(request)
    if not user or user.get("disabled"):
        return err(401, "未登录")
    return {"ok": True, "user": user}


@app.post("/auth-api/register")
def register(body: RegisterIn, request: Request, response: Response):
    username = body.username.strip()
    password = body.password
    if not USERNAME_RE.fullmatch(username):
        return err(400, "用户名需为 2-20 位中文、字母、数字或下划线")
    problem = password_problem(password)
    if problem:
        return err(400, problem)
    conn = db_conn()
    try:
        if get_setting(conn, "registration_enabled", "1") != "1":
            return err(403, "当前已关闭注册，请联系管理员")
        with conn.cursor() as cur:
            cur.execute("SELECT id FROM users WHERE username = %s", (username,))
            if cur.fetchone():
                return err(409, "用户名已存在")
            cur.execute(
                "INSERT INTO users(username, password_hash, role) VALUES (%s, %s, 'guest')",
                (username, hash_password(password)),
            )
            uid = cur.lastrowid
            token = make_session(conn, uid, request)
        conn.commit()
        set_session_cookie(response, token)
        user = {
            "id": uid, "username": username, "role": "guest",
            "can_view_coords": False, "can_draw": False, "can_manage": False,
            "is_owner": False, "disabled": False,
            "created_ms": int(time.time() * 1000), "last_login_ms": None,
        }
        return {"ok": True, "user": user}
    except Exception as exc:  # noqa: BLE001
        conn.rollback()
        return err(500, f"注册失败：{exc}")
    finally:
        conn.close()


@app.post("/auth-api/login")
def login(body: LoginIn, request: Request, response: Response):
    username = body.username.strip()
    password = body.password
    ip = request.client.host if request.client else ""
    key = f"{ip}|{username.lower()}"
    wait = login_locked(key)
    if wait > 0:
        return err(429, f"尝试次数过多，请 {wait} 秒后再试")
    conn = db_conn()
    try:
        with conn.cursor() as cur:
            cur.execute(f"SELECT {USER_COLUMNS}, password_hash FROM users WHERE username = %s", (username,))
            row = cur.fetchone()
        if not row or not verify_password(password, row.get("password_hash") or ""):
            login_fail(key)
            return err(401, "用户名或密码错误")
        if row.get("disabled"):
            return err(403, "账号已被禁用，请联系管理员")
        login_success(key)
        token = make_session(conn, row["id"], request)
        with conn.cursor() as cur:
            cur.execute("UPDATE users SET last_login_at = NOW() WHERE id = %s", (row["id"],))
        conn.commit()
        set_session_cookie(response, token)
        row["last_login_ms"] = int(time.time() * 1000)
        return {"ok": True, "user": user_public(row)}
    except Exception as exc:  # noqa: BLE001
        conn.rollback()
        return err(500, f"登录失败：{exc}")
    finally:
        conn.close()


@app.post("/auth-api/logout")
def logout(request: Request, response: Response):
    token = request.cookies.get(COOKIE_NAME)
    if token:
        th = sha256_hex(token)
        try:
            conn = db_conn()
            try:
                with conn.cursor() as cur:
                    cur.execute("DELETE FROM sessions WHERE token_hash = %s", (th,))
                conn.commit()
            finally:
                conn.close()
        except Exception:  # noqa: BLE001
            pass
    clear_session_cookie(response)
    return {"ok": True}


@app.post("/auth-api/change-password")
def change_password(body: PasswordIn, request: Request):
    user = require_user(request)
    problem = password_problem(body.new_password)
    if problem:
        return err(400, problem)
    conn = db_conn()
    try:
        row = get_user_row(conn, user["id"])
        if not row or not verify_password(body.old_password, row["password_hash"]):
            return err(400, "原密码错误")
        token = request.cookies.get(COOKIE_NAME) or ""
        with conn.cursor() as cur:
            cur.execute("UPDATE users SET password_hash = %s WHERE id = %s",
                        (hash_password(body.new_password), user["id"]))
        drop_user_sessions(conn, user["id"], keep_hash=sha256_hex(token) if token else None)
        conn.commit()
        return {"ok": True}
    except Exception as exc:  # noqa: BLE001
        conn.rollback()
        return err(500, str(exc))
    finally:
        conn.close()


# ---------------------------------------------------------------- drawings
def _finite_number(value: Any) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(float(value)) and abs(float(value)) <= 1e7


def validate_drawing(payload: Any) -> tuple[Optional[dict], Optional[str]]:
    if not isinstance(payload, dict):
        return None, "数据格式错误"
    kind = payload.get("kind")
    if kind not in DRAW_KINDS:
        return None, "不支持的绘制类型"
    color = payload.get("color", "#e53935")
    if not isinstance(color, str) or not COLOR_RE.fullmatch(color):
        return None, "颜色格式错误（如 #e53935）"
    color = color.lower()
    try:
        width = int(payload.get("width", 4))
    except Exception:  # noqa: BLE001
        return None, "线宽错误"
    if width < 1 or width > 16:
        return None, "线宽需在 1-16 之间"
    if kind == "parcel":
        cell = payload.get("cell")
        if (not isinstance(cell, (list, tuple)) or len(cell) != 2
                or not all(isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(float(v)) for v in cell)):
            return None, "地块坐标无效"
        cx, cz = int(round(float(cell[0]))), int(round(float(cell[1])))
        if abs(cx) > 100000 or abs(cz) > 100000:
            return None, "地块坐标超出范围"
        mode = payload.get("mode") if payload.get("mode") in ("territory", "cell") else "cell"
        t_idx = payload.get("territory_index")
        if not isinstance(t_idx, int) or isinstance(t_idx, bool) or t_idx < 1 or t_idx > 100000:
            t_idx = None
        t_id = payload.get("territory_id")
        if not isinstance(t_id, int) or isinstance(t_id, bool) or t_id < 0 or t_id > 10**9:
            t_id = None
        t_name = payload.get("territory_name")
        if not isinstance(t_name, str):
            t_name = ""
        t_name = t_name.strip()[:40]
        if any(ord(ch) < 32 for ch in t_name):
            t_name = ""
        if mode == "territory" and not t_idx:
            mode = "cell"
        geometry = {
            "cell": [cx, cz], "mode": mode,
            "territory_index": t_idx if mode == "territory" else None,
            "territory_id": t_id if mode == "territory" else None,
            "territory_name": t_name if mode == "territory" else "",
        }
        return {"kind": kind, "color": color, "width": width, "emoji": None, "size": None, "geometry": geometry}, None
    if kind == "text":
        text = payload.get("text")
        if not isinstance(text, str):
            return None, "缺少文字内容"
        text = text.replace("\r\n", "\n").replace("\r", "\n").strip()
        if not text or len(text) > 200 or any((ord(ch) < 32 and ch != "\n") for ch in text):
            return None, "文字内容无效（1-200 字符）"
        point = payload.get("point")
        if not isinstance(point, (list, tuple)) or len(point) != 2 or not all(_finite_number(v) for v in point):
            return None, "文字位置无效"
        try:
            font_size = int(payload.get("font_size", 20))
        except Exception:  # noqa: BLE001
            return None, "字号错误"
        if font_size < 10 or font_size > 96:
            return None, "字号需在 10-96 之间"
        geometry = {
            "point": [round(float(point[0]), 4), round(float(point[1]), 4)],
            "text": text,
            "font_size": font_size,
        }
        return {"kind": kind, "color": color, "width": width, "emoji": None, "size": None, "geometry": geometry}, None
    if kind == "emoji":
        emoji = payload.get("emoji")
        if not isinstance(emoji, str):
            return None, "缺少表情符号"
        emoji = emoji.strip()
        if not emoji or len(emoji) > 16 or any(ord(ch) < 32 for ch in emoji):
            return None, "表情符号无效"
        point = payload.get("point")
        if not isinstance(point, (list, tuple)) or len(point) != 2 or not all(_finite_number(v) for v in point):
            return None, "表情位置无效"
        try:
            size = int(payload.get("size", 32))
        except Exception:  # noqa: BLE001
            return None, "表情大小错误"
        if size < 12 or size > 96:
            return None, "表情大小需在 12-96 之间"
        geometry = {"point": [round(float(point[0]), 4), round(float(point[1]), 4)]}
        return {"kind": kind, "color": color, "width": width, "emoji": emoji, "size": size, "geometry": geometry}, None
    points = payload.get("points")
    if not isinstance(points, (list, tuple)):
        return None, "缺少坐标点"
    max_points = 2 if kind in ("arrow", "rect") else 2000
    if len(points) < 2 or len(points) > max_points:
        return None, f"坐标点数量需在 2-{max_points} 之间"
    clean_points = []
    for item in points:
        if not isinstance(item, (list, tuple)) or len(item) != 2 or not all(_finite_number(v) for v in item):
            return None, "坐标点格式错误"
        clean_points.append([round(float(item[0]), 4), round(float(item[1]), 4)])
    if kind == "rect":
        a, b = clean_points
        if abs(a[0] - b[0]) < 1e-6 or abs(a[1] - b[1]) < 1e-6:
            return None, "矩形太小"
    geometry = {"points": clean_points}
    return {"kind": kind, "color": color, "width": width, "emoji": None, "size": None, "geometry": geometry}, None


async def _read_json(request: Request) -> Any:
    raw = await request.body()
    if len(raw) > 300_000:
        raise HTTPException(status_code=413, detail="数据过大")
    try:
        return json.loads(raw.decode("utf-8"))
    except Exception:  # noqa: BLE001
        raise HTTPException(status_code=400, detail="JSON 格式错误")


@app.get("/auth-api/drawings")
def list_drawings(request: Request):
    require_user(request, perm="can_draw")
    conn = db_conn()
    try:
        with conn.cursor() as cur:
            cur.execute(f"SELECT {DRAW_COLUMNS} FROM drawings ORDER BY id ASC LIMIT 2000")
            rows = cur.fetchall()
        return {"ok": True, "drawings": [drawing_public(r) for r in rows]}
    finally:
        conn.close()


@app.post("/auth-api/drawings")
async def create_drawing(request: Request):
    user = require_user(request, perm="can_draw")
    payload = await _read_json(request)
    clean, problem = validate_drawing(payload)
    if problem:
        return err(400, problem)
    geometry_json = json.dumps(clean["geometry"], ensure_ascii=False, separators=(",", ":"))
    if len(geometry_json.encode("utf-8")) > 200_000:
        return err(413, "绘制数据过大")
    conn = db_conn()
    try:
        with conn.cursor() as cur:
            cur.execute(
                "INSERT INTO drawings(user_id, username, kind, color, width, emoji, size, geometry) "
                "VALUES (%s, %s, %s, %s, %s, %s, %s, %s)",
                (user["id"], user["username"], clean["kind"], clean["color"], clean["width"],
                 clean["emoji"], clean["size"], geometry_json),
            )
            did = cur.lastrowid
            cur.execute(
                "INSERT INTO drawing_logs(drawing_id, user_id, username, action, kind, color, geometry) "
                "VALUES (%s, %s, %s, 'create', %s, %s, %s)",
                (did, user["id"], user["username"], clean["kind"], clean["color"], geometry_json),
            )
            cur.execute(f"SELECT {DRAW_COLUMNS} FROM drawings WHERE id = %s", (did,))
            row = cur.fetchone()
        conn.commit()
        return {"ok": True, "drawing": drawing_public(row)}
    except Exception as exc:  # noqa: BLE001
        conn.rollback()
        return err(500, f"保存失败：{exc}")
    finally:
        conn.close()


@app.delete("/auth-api/drawings/{drawing_id}")
def delete_drawing(drawing_id: int, request: Request):
    user = require_user(request, perm="can_draw")
    conn = db_conn()
    try:
        with conn.cursor() as cur:
            cur.execute(f"SELECT {DRAW_COLUMNS} FROM drawings WHERE id = %s", (drawing_id,))
            row = cur.fetchone()
            if not row:
                return err(404, "绘制不存在")
            if not user.get("can_manage") and row["user_id"] != user["id"]:
                return err(403, "只能删除自己绘制的内容")
            geometry_json = json.dumps(decode_json_col(row.get("geometry")), ensure_ascii=False, separators=(",", ":"))
            cur.execute(
                "INSERT INTO drawing_logs(drawing_id, user_id, username, action, kind, color, geometry) "
                "VALUES (%s, %s, %s, 'delete', %s, %s, %s)",
                (drawing_id, user["id"], user["username"], row["kind"], row["color"], geometry_json),
            )
            cur.execute("DELETE FROM drawings WHERE id = %s", (drawing_id,))
        conn.commit()
        return {"ok": True}
    except Exception as exc:  # noqa: BLE001
        conn.rollback()
        return err(500, f"删除失败：{exc}")
    finally:
        conn.close()


@app.get("/auth-api/drawings/logs")
def drawing_logs(request: Request, limit: int = Query(default=100, ge=1, le=500)):
    user = require_user(request, perm="can_draw")
    conn = db_conn()
    try:
        with conn.cursor() as cur:
            if user.get("can_manage"):
                cur.execute(f"SELECT {LOG_COLUMNS} FROM drawing_logs ORDER BY id DESC LIMIT %s", (limit,))
            else:
                cur.execute(f"SELECT {LOG_COLUMNS} FROM drawing_logs WHERE user_id = %s ORDER BY id DESC LIMIT %s",
                            (user["id"], limit))
            rows = cur.fetchall()
        return {"ok": True, "logs": [log_public(r) for r in rows]}
    finally:
        conn.close()


# ---------------------------------------------------------------- account management
@app.get("/auth-api/admin/users")
def admin_users(request: Request):
    require_user(request, perm="can_manage")
    conn = db_conn()
    try:
        with conn.cursor() as cur:
            cur.execute(f"SELECT {USER_COLUMNS} FROM users ORDER BY id ASC")
            rows = cur.fetchall()
        return {"ok": True, "users": [user_public(r) for r in rows]}
    finally:
        conn.close()


def _can_touch(actor: dict, target: dict, *, demote_or_manage: bool = False) -> Optional[str]:
    if target.get("is_owner"):
        return "超级管理员账号受保护，不能通过页面修改"
    if actor.get("id") == target.get("id"):
        return "不能通过管理接口修改自己的账号"
    if not actor.get("is_owner") and (target.get("can_manage") or target.get("role") == "admin"):
        return "只有超级管理员可以管理管理员/管理权限账号"
    if not actor.get("is_owner") and demote_or_manage:
        return "只有超级管理员可以授予或调整管理权限"
    return None


@app.post("/auth-api/admin/create-user")
def admin_create_user(body: CreateUserIn, request: Request):
    actor = require_user(request, perm="can_manage")
    username = body.username.strip()
    role = body.role.strip()
    if not USERNAME_RE.fullmatch(username):
        return err(400, "用户名需为 2-20 位中文、字母、数字或下划线")
    problem = password_problem(body.password)
    if problem:
        return err(400, problem)
    if role not in ROLE_PRESETS:
        return err(400, "无效角色")
    preset = ROLE_PRESETS[role]
    can_view = preset["can_view_coords"] if body.can_view_coords is None else int(bool(body.can_view_coords))
    can_draw = preset["can_draw"] if body.can_draw is None else int(bool(body.can_draw))
    can_manage = preset["can_manage"] if body.can_manage is None else int(bool(body.can_manage))
    if role == "admin":
        can_view = can_draw = can_manage = 1
    if not actor.get("is_owner") and (role == "admin" or can_manage):
        return err(403, "只有超级管理员可以创建管理员账号或授予管理权限")
    conn = db_conn()
    try:
        with conn.cursor() as cur:
            cur.execute("SELECT id FROM users WHERE username = %s", (username,))
            if cur.fetchone():
                return err(409, "用户名已存在")
            cur.execute(
                "INSERT INTO users(username, password_hash, role, can_view_coords, can_draw, can_manage) "
                "VALUES (%s, %s, %s, %s, %s, %s)",
                (username, hash_password(body.password), role, can_view, can_draw, can_manage),
            )
            uid = cur.lastrowid
        created = get_user_row(conn, uid)
        audit(conn, actor, "create_user", created, {"role": role, "can_view_coords": can_view,
              "can_draw": can_draw, "can_manage": can_manage}, request)
        conn.commit()
        return {"ok": True, "user": user_public(created)}
    except Exception as exc:  # noqa: BLE001
        conn.rollback()
        return err(500, f"创建失败：{exc}")
    finally:
        conn.close()


@app.post("/auth-api/admin/update-user")
def admin_update_user(body: UpdateUserIn, request: Request):
    actor = require_user(request, perm="can_manage")
    conn = db_conn()
    try:
        target = get_user_row(conn, body.user_id)
        if not target:
            return err(404, "用户不存在")
        role = body.role.strip() if body.role is not None else target["role"]
        if role not in ROLE_PRESETS:
            return err(400, "无效角色")
        preset = ROLE_PRESETS[role]
        old = {
            "role": target["role"],
            "can_view_coords": int(bool(target["can_view_coords"])),
            "can_draw": int(bool(target["can_draw"])),
            "can_manage": int(bool(target["can_manage"])),
            "disabled": int(bool(target["disabled"])),
        }
        role_changed = role != target["role"]
        # preset applies when role is changed; explicit flags override when allowed
        base = preset if role_changed else old
        new_view = base["can_view_coords"] if body.can_view_coords is None else int(bool(body.can_view_coords))
        new_draw = base["can_draw"] if body.can_draw is None else int(bool(body.can_draw))
        new_manage = base["can_manage"] if body.can_manage is None else int(bool(body.can_manage))
        if role == "admin":
            new_view = new_draw = new_manage = 1
        new_disabled = old["disabled"] if body.disabled is None else int(bool(body.disabled))
        # guard: only owner may grant admin/manage privileges or modify managers/admins
        guard = _can_touch(actor, target)
        if guard:
            return err(403, guard)
        if not actor.get("is_owner") and (role == "admin" or new_manage == 1):
            return err(403, "只有超级管理员可以授予或调整管理权限")
        if body.password is not None:
            problem = password_problem(body.password)
            if problem:
                return err(400, problem)
        revoking = (new_view < old["can_view_coords"] or new_draw < old["can_draw"] or new_manage < old["can_manage"]
                    or (new_disabled and not old["disabled"]))
        changed = (role != old["role"] or new_view != old["can_view_coords"] or new_draw != old["can_draw"]
                   or new_manage != old["can_manage"] or new_disabled != old["disabled"] or body.password is not None)
        if not changed:
            return {"ok": True, "user": user_public(target)}
        with conn.cursor() as cur:
            cur.execute(
                "UPDATE users SET role = %s, can_view_coords = %s, can_draw = %s, can_manage = %s, disabled = %s WHERE id = %s",
                (role, new_view, new_draw, new_manage, new_disabled, target["id"]),
            )
            if body.password is not None:
                cur.execute("UPDATE users SET password_hash = %s WHERE id = %s",
                            (hash_password(body.password), target["id"]))
        # revoking permissions / disabling / resetting password kills sessions immediately;
        # pure promotions stay logged in and pick up silently
        if revoking or body.password is not None or new_disabled:
            drop_user_sessions(conn, target["id"])
        updated = get_user_row(conn, target["id"])
        detail = {
            "role": role,
            "can_view_coords": new_view,
            "can_draw": new_draw,
            "can_manage": new_manage,
            "disabled": new_disabled,
            "password_reset": body.password is not None,
        }
        audit(conn, actor, "update_user", updated, detail, request)
        conn.commit()
        return {"ok": True, "user": user_public(updated)}
    except Exception as exc:  # noqa: BLE001
        conn.rollback()
        return err(500, f"更新失败：{exc}")
    finally:
        conn.close()


@app.post("/auth-api/admin/delete-user")
def admin_delete_user(body: UserIdIn, request: Request):
    actor = require_user(request, perm="can_manage")
    conn = db_conn()
    try:
        target = get_user_row(conn, body.user_id)
        if not target:
            return err(404, "用户不存在")
        guard = _can_touch(actor, target)
        if guard:
            return err(403, guard)
        with conn.cursor() as cur:
            cur.execute("DELETE FROM users WHERE id = %s", (target["id"],))
        audit(conn, actor, "delete_user", target, {"username": target["username"], "role": target["role"]}, request)
        conn.commit()
        return {"ok": True}
    except Exception as exc:  # noqa: BLE001
        conn.rollback()
        return err(500, f"删除失败：{exc}")
    finally:
        conn.close()


@app.post("/auth-api/admin/force-logout")
def admin_force_logout(body: UserIdIn, request: Request):
    actor = require_user(request, perm="can_manage")
    conn = db_conn()
    try:
        target = get_user_row(conn, body.user_id)
        if not target:
            return err(404, "用户不存在")
        guard = _can_touch(actor, target)
        if guard:
            return err(403, guard)
        drop_user_sessions(conn, target["id"])
        audit(conn, actor, "force_logout", target, None, request)
        conn.commit()
        return {"ok": True}
    except Exception as exc:  # noqa: BLE001
        conn.rollback()
        return err(500, f"操作失败：{exc}")
    finally:
        conn.close()


@app.get("/auth-api/admin/admin-logs")
def admin_logs(request: Request, limit: int = Query(default=200, ge=1, le=500)):
    require_user(request, perm="can_manage")
    conn = db_conn()
    try:
        with conn.cursor() as cur:
            cur.execute(f"SELECT {ADMIN_LOG_COLUMNS} FROM admin_logs ORDER BY id DESC LIMIT %s", (limit,))
            rows = cur.fetchall()
        return {"ok": True, "logs": [admin_log_public(r) for r in rows]}
    finally:
        conn.close()


@app.get("/auth-api/admin/settings")
def admin_settings_get(request: Request):
    require_user(request, perm="can_manage")
    conn = db_conn()
    try:
        return {"ok": True, "registration_enabled": get_setting(conn, "registration_enabled", "1") == "1"}
    finally:
        conn.close()


@app.post("/auth-api/admin/settings")
def admin_settings_set(body: SettingsIn, request: Request):
    actor = require_user(request, perm="can_manage")
    conn = db_conn()
    try:
        if body.registration_enabled is not None:
            set_setting(conn, "registration_enabled", "1" if body.registration_enabled else "0")
            audit(conn, actor, "update_settings", None, {"registration_enabled": body.registration_enabled}, request)
        conn.commit()
        return {"ok": True, "registration_enabled": get_setting(conn, "registration_enabled", "1") == "1"}
    except Exception as exc:  # noqa: BLE001
        conn.rollback()
        return err(500, str(exc))
    finally:
        conn.close()


def cli_create_admin(username: str, password: str) -> int:
    username = username.strip()
    if not USERNAME_RE.fullmatch(username):
        print("invalid username", file=sys.stderr)
        return 2
    problem = password_problem(password)
    if problem:
        print(problem, file=sys.stderr)
        return 2
    ensure_schema()
    conn = db_conn()
    try:
        with conn.cursor() as cur:
            cur.execute("SELECT id FROM users WHERE username = %s", (username,))
            row = cur.fetchone()
            if row:
                cur.execute(
                    "UPDATE users SET password_hash = %s, role = 'admin', can_view_coords = 1, can_draw = 1, "
                    "can_manage = 1, is_owner = 1, disabled = 0 WHERE id = %s",
                    (hash_password(password), row["id"]),
                )
                action = "updated"
            else:
                cur.execute(
                    "INSERT INTO users(username, password_hash, role, can_view_coords, can_draw, can_manage, is_owner) "
                    "VALUES (%s, %s, 'admin', 1, 1, 1, 1)",
                    (username, hash_password(password)),
                )
                action = "created"
        conn.commit()
        print(f"owner/admin {action}: {username}")
        return 0
    finally:
        conn.close()


if __name__ == "__main__":
    if len(sys.argv) >= 4 and sys.argv[1] == "create-admin":
        raise SystemExit(cli_create_admin(sys.argv[2], sys.argv[3]))
    if len(sys.argv) >= 2 and sys.argv[1] == "init-schema":
        ensure_schema()
        print("schema ok")
        raise SystemExit(0)
    print("usage: auth_server.py create-admin <username> <password>", file=sys.stderr)
    raise SystemExit(2)
