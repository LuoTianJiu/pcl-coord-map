#!/usr/bin/env python3
"""SimMC strategic map auth + drawing backend (MySQL).

Endpoints are served under /auth-api/ by nginx -> 127.0.0.1:44568.
Roles: guest (registered + QQ bound) -> member (promoted by admin) -> admin.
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
import time
from datetime import datetime, timedelta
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
QQ_RE = re.compile(r"^[1-9][0-9]{4,11}$")
COLOR_RE = re.compile(r"^#[0-9a-fA-F]{6}$")
VALID_ROLES = ("guest", "member", "admin")
DRAW_KINDS = ("arrow", "line", "freehand", "emoji")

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
        qq VARCHAR(16) DEFAULT NULL,
        role ENUM('guest', 'member', 'admin') NOT NULL DEFAULT 'guest',
        created_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
        updated_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
        last_login_at DATETIME DEFAULT NULL,
        UNIQUE KEY uq_users_username (username),
        UNIQUE KEY uq_users_qq (qq)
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
        kind ENUM('arrow', 'line', 'freehand', 'emoji') NOT NULL,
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
        host=cfg["host"],
        port=cfg["port"],
        user=cfg["user"],
        password=cfg["password"],
        database=cfg["database"],
        charset="utf8mb4",
        cursorclass=DictCursor,
        autocommit=False,
        connect_timeout=5,
        read_timeout=10,
        write_timeout=10,
    )


def ensure_schema() -> None:
    conn = db_conn()
    try:
        with conn.cursor() as cur:
            for stmt in SCHEMA_STATEMENTS:
                cur.execute(stmt)
        conn.commit()
    finally:
        conn.close()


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


def user_public(row: dict) -> dict:
    return {
        "id": row.get("id"),
        "username": row.get("username"),
        "qq": row.get("qq"),
        "role": row.get("role"),
        "created_ms": row.get("created_ms"),
        "last_login_ms": row.get("last_login_ms"),
    }


USER_COLUMNS = (
    "id, username, qq, role, "
    "UNIX_TIMESTAMP(created_at) * 1000 AS created_ms, "
    "UNIX_TIMESTAMP(last_login_at) * 1000 AS last_login_ms"
)
DRAW_COLUMNS = (
    "id, user_id, username, kind, color, width, emoji, size, geometry, "
    "UNIX_TIMESTAMP(created_at) * 1000 AS created_ms"
)
LOG_COLUMNS = (
    "id, drawing_id, user_id, username, action, kind, color, geometry, "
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


def current_user(request: Request) -> Optional[dict]:
    token = request.cookies.get(COOKIE_NAME)
    if not token or len(token) > 200:
        return None
    th = sha256_hex(token)
    conn = db_conn()
    try:
        with conn.cursor() as cur:
            cur.execute(
                "SELECT u.id, u.username, u.qq, u.role, "
                "UNIX_TIMESTAMP(u.created_at) * 1000 AS created_ms, "
                "UNIX_TIMESTAMP(u.last_login_at) * 1000 AS last_login_ms "
                "FROM sessions s JOIN users u ON u.id = s.user_id "
                "WHERE s.token_hash = %s AND s.expires_at > NOW()",
                (th,),
            )
            row = cur.fetchone()
            return user_public(row) if row else None
    finally:
        conn.close()


def require_user(request: Request, *, need_qq: bool = True, roles: Optional[tuple] = None) -> dict:
    user = current_user(request)
    if not user:
        raise HTTPException(status_code=401, detail="请先登录")
    if need_qq and not user.get("qq"):
        raise HTTPException(status_code=403, detail="请先绑定 QQ")
    if roles and user.get("role") not in roles:
        raise HTTPException(status_code=403, detail="权限不足：需要成员及以上权限")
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
    return token


def set_session_cookie(response: Response, token: str) -> None:
    response.set_cookie(
        key=COOKIE_NAME,
        value=token,
        max_age=SESSION_DAYS * 86400,
        httponly=True,
        samesite="lax",
        secure=False,
        path="/",
    )


def clear_session_cookie(response: Response) -> None:
    response.delete_cookie(COOKIE_NAME, path="/")


def err(status: int, message: str) -> JSONResponse:
    return JSONResponse({"ok": False, "error": message}, status_code=status)


class RegisterIn(BaseModel):
    username: str
    password: str


class LoginIn(BaseModel):
    username: str
    password: str


class QQIn(BaseModel):
    qq: str


class PasswordIn(BaseModel):
    old_password: str
    new_password: str


class RoleIn(BaseModel):
    user_id: int
    role: str


# ---------------------------------------------------------------- app
app = FastAPI(title="SimMC Auth", docs_url=None, redoc_url=None, openapi_url=None)


@app.exception_handler(HTTPException)
async def http_exc_handler(request: Request, exc: HTTPException):
    return JSONResponse({"ok": False, "error": str(exc.detail)}, status_code=exc.status_code)


@app.get("/auth-api/health")
def health():
    ok = False
    version = ""
    try:
        conn = db_conn()
        try:
            with conn.cursor() as cur:
                cur.execute("SELECT VERSION() AS v")
                version = cur.fetchone()["v"]
                ok = True
        finally:
            conn.close()
    except Exception as exc:  # noqa: BLE001
        return JSONResponse({"ok": False, "error": str(exc)}, status_code=500)
    return {"ok": ok, "mysql": version}


@app.get("/auth-api/nginx-auth")
def nginx_auth(request: Request):
    try:
        user = current_user(request)
    except Exception:  # noqa: BLE001
        return Response(status_code=401)
    if not user or not user.get("qq"):
        return Response(status_code=401)
    return Response(status_code=204)


@app.get("/auth-api/me")
def me(request: Request):
    user = current_user(request)
    if not user:
        return err(401, "未登录")
    return {"ok": True, "user": user}


@app.post("/auth-api/register")
def register(body: RegisterIn, request: Request, response: Response):
    username = body.username.strip()
    password = body.password
    if not USERNAME_RE.fullmatch(username):
        return err(400, "用户名需为 2-20 位中文、字母、数字或下划线")
    if len(password) < 6 or len(password) > 72:
        return err(400, "密码长度需为 6-72 位")
    conn = db_conn()
    try:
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
            "id": uid,
            "username": username,
            "qq": None,
            "role": "guest",
            "created_ms": int(time.time() * 1000),
            "last_login_ms": None,
        }
        return {"ok": True, "user": user, "needs_qq": True}
    except Exception as exc:  # noqa: BLE001
        conn.rollback()
        return err(500, f"注册失败：{exc}")
    finally:
        conn.close()


@app.post("/auth-api/login")
def login(body: LoginIn, request: Request, response: Response):
    username = body.username.strip()
    password = body.password
    conn = db_conn()
    try:
        with conn.cursor() as cur:
            cur.execute(f"SELECT {USER_COLUMNS}, password_hash FROM users WHERE username = %s", (username,))
            row = cur.fetchone()
        if not row or not verify_password(password, row.get("password_hash") or ""):
            return err(401, "用户名或密码错误")
        with conn.cursor() as cur:
            cur.execute("UPDATE users SET last_login_at = NOW() WHERE id = %s", (row["id"],))
            token = make_session(conn, row["id"], request)
        conn.commit()
        set_session_cookie(response, token)
        row["last_login_ms"] = int(time.time() * 1000)
        user = user_public(row)
        return {"ok": True, "user": user, "needs_qq": not bool(user.get("qq"))}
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


@app.post("/auth-api/bind-qq")
def bind_qq(body: QQIn, request: Request):
    user = require_user(request, need_qq=False)
    qq = body.qq.strip()
    if not QQ_RE.fullmatch(qq):
        return err(400, "QQ 号格式不正确（5-12 位数字，不能以 0 开头）")
    conn = db_conn()
    try:
        with conn.cursor() as cur:
            cur.execute(f"SELECT {USER_COLUMNS} FROM users WHERE id = %s", (user["id"],))
            row = cur.fetchone()
            if not row:
                return err(404, "用户不存在")
            if row.get("qq"):
                if row["qq"] == qq:
                    return {"ok": True, "user": user_public(row)}
                return err(409, "已绑定 QQ，不能修改")
            cur.execute("SELECT id FROM users WHERE qq = %s", (qq,))
            other = cur.fetchone()
            if other:
                return err(409, "该 QQ 已被其他账号绑定")
            cur.execute("UPDATE users SET qq = %s WHERE id = %s", (qq, user["id"]))
            cur.execute(f"SELECT {USER_COLUMNS} FROM users WHERE id = %s", (user["id"],))
            updated = cur.fetchone()
        conn.commit()
        return {"ok": True, "user": user_public(updated)}
    except Exception as exc:  # noqa: BLE001
        conn.rollback()
        return err(500, f"绑定失败：{exc}")
    finally:
        conn.close()


@app.post("/auth-api/change-password")
def change_password(body: PasswordIn, request: Request):
    user = require_user(request, need_qq=False)
    if len(body.new_password) < 6 or len(body.new_password) > 72:
        return err(400, "新密码长度需为 6-72 位")
    conn = db_conn()
    try:
        with conn.cursor() as cur:
            cur.execute("SELECT password_hash FROM users WHERE id = %s", (user["id"],))
            row = cur.fetchone()
            if not row or not verify_password(body.old_password, row["password_hash"]):
                return err(400, "原密码错误")
            cur.execute("UPDATE users SET password_hash = %s WHERE id = %s", (hash_password(body.new_password), user["id"]))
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
        return {
            "kind": kind, "color": color, "width": width,
            "emoji": emoji, "size": size, "geometry": geometry,
        }, None

    points = payload.get("points")
    if not isinstance(points, (list, tuple)):
        return None, "缺少坐标点"
    max_points = 2 if kind == "arrow" else 2000
    if len(points) < 2 or len(points) > max_points:
        return None, f"坐标点数量需在 2-{max_points} 之间"
    clean_points = []
    for item in points:
        if not isinstance(item, (list, tuple)) or len(item) != 2 or not all(_finite_number(v) for v in item):
            return None, "坐标点格式错误"
        clean_points.append([round(float(item[0]), 4), round(float(item[1]), 4)])
    geometry = {"points": clean_points}
    return {"kind": kind, "color": color, "width": width, "emoji": None, "size": None, "geometry": geometry}, None


@app.get("/auth-api/drawings")
def list_drawings(request: Request):
    require_user(request, need_qq=True)
    conn = db_conn()
    try:
        with conn.cursor() as cur:
            cur.execute(f"SELECT {DRAW_COLUMNS} FROM drawings ORDER BY id ASC LIMIT 2000")
            rows = cur.fetchall()
        return {"ok": True, "drawings": [drawing_public(r) for r in rows]}
    finally:
        conn.close()


async def _read_json(request: Request) -> Any:
    raw = await request.body()
    if len(raw) > 300_000:
        raise HTTPException(status_code=413, detail="数据过大")
    try:
        return json.loads(raw.decode("utf-8"))
    except Exception:  # noqa: BLE001
        raise HTTPException(status_code=400, detail="JSON 格式错误")


@app.post("/auth-api/drawings")
async def create_drawing(request: Request):
    user = require_user(request, need_qq=True, roles=("member", "admin"))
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
                (user["id"], user["username"], clean["kind"], clean["color"], clean["width"], clean["emoji"], clean["size"], geometry_json),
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
    user = require_user(request, need_qq=True, roles=("member", "admin"))
    conn = db_conn()
    try:
        with conn.cursor() as cur:
            cur.execute(f"SELECT {DRAW_COLUMNS} FROM drawings WHERE id = %s", (drawing_id,))
            row = cur.fetchone()
            if not row:
                return err(404, "绘制不存在")
            if user["role"] != "admin" and row["user_id"] != user["id"]:
                return err(403, "只能删除自己绘制的内容")
            geometry = decode_json_col(row.get("geometry"))
            geometry_json = json.dumps(geometry, ensure_ascii=False, separators=(",", ":"))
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
    user = require_user(request, need_qq=True)
    conn = db_conn()
    try:
        with conn.cursor() as cur:
            if user["role"] == "admin":
                cur.execute(f"SELECT {LOG_COLUMNS} FROM drawing_logs ORDER BY id DESC LIMIT %s", (limit,))
            else:
                cur.execute(f"SELECT {LOG_COLUMNS} FROM drawing_logs WHERE user_id = %s ORDER BY id DESC LIMIT %s", (user["id"], limit))
            rows = cur.fetchall()
        return {"ok": True, "logs": [log_public(r) for r in rows]}
    finally:
        conn.close()


# ---------------------------------------------------------------- admin
@app.get("/auth-api/admin/users")
def admin_users(request: Request):
    require_user(request, need_qq=True, roles=("admin",))
    conn = db_conn()
    try:
        with conn.cursor() as cur:
            cur.execute(f"SELECT {USER_COLUMNS} FROM users ORDER BY id ASC")
            rows = cur.fetchall()
        return {"ok": True, "users": [user_public(r) for r in rows]}
    finally:
        conn.close()


@app.post("/auth-api/admin/set-role")
def admin_set_role(body: RoleIn, request: Request):
    admin = require_user(request, need_qq=True, roles=("admin",))
    role = body.role.strip()
    if role not in ("guest", "member"):
        return err(400, "只能设置为游客或成员")
    conn = db_conn()
    try:
        with conn.cursor() as cur:
            cur.execute(f"SELECT {USER_COLUMNS} FROM users WHERE id = %s", (body.user_id,))
            target = cur.fetchone()
            if not target:
                return err(404, "用户不存在")
            if target["role"] == "admin":
                return err(400, "不能修改管理员账号")
            if target["id"] == admin["id"]:
                return err(400, "不能修改自己的角色")
            cur.execute("UPDATE users SET role = %s WHERE id = %s", (role, target["id"]))
            cur.execute(f"SELECT {USER_COLUMNS} FROM users WHERE id = %s", (target["id"],))
            updated = cur.fetchone()
        conn.commit()
        return {"ok": True, "user": user_public(updated)}
    except Exception as exc:  # noqa: BLE001
        conn.rollback()
        return err(500, str(exc))
    finally:
        conn.close()


def cli_create_admin(username: str, password: str, qq: Optional[str] = None) -> int:
    username = username.strip()
    if not USERNAME_RE.fullmatch(username) or len(password) < 6:
        print("invalid username or password", file=sys.stderr)
        return 2
    if qq and not QQ_RE.fullmatch(qq):
        print("invalid qq", file=sys.stderr)
        return 2
    ensure_schema()
    conn = db_conn()
    try:
        with conn.cursor() as cur:
            cur.execute("SELECT id, role FROM users WHERE username = %s", (username,))
            row = cur.fetchone()
            if row:
                cur.execute(
                    "UPDATE users SET password_hash = %s, role = 'admin', qq = COALESCE(%s, qq) WHERE id = %s",
                    (hash_password(password), qq, row["id"]),
                )
                action = "updated"
            else:
                cur.execute(
                    "INSERT INTO users(username, password_hash, qq, role) VALUES (%s, %s, %s, 'admin')",
                    (username, hash_password(password), qq),
                )
                action = "created"
        conn.commit()
        print(f"admin {action}: {username}")
        return 0
    finally:
        conn.close()


if __name__ == "__main__":
    if len(sys.argv) >= 4 and sys.argv[1] == "create-admin":
        raise SystemExit(cli_create_admin(sys.argv[2], sys.argv[3], sys.argv[4] if len(sys.argv) > 4 else None))
    if len(sys.argv) >= 2 and sys.argv[1] == "init-schema":
        ensure_schema()
        print("schema ok")
        raise SystemExit(0)
    print("usage: auth_server.py create-admin <username> <password> [qq]", file=sys.stderr)
    raise SystemExit(2)
