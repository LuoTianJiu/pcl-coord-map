#!/usr/bin/env python3
"""SimMC strategic map auth + drawing backend (MySQL + QQ Connect OAuth).

Served under /auth-api/ by nginx -> 127.0.0.1:44568.
Roles: guest (QQ OAuth verified) -> member (promoted by admin) -> admin.
Guests: map yes, strategic board & live coordinates no (silent).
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
import urllib.parse
import urllib.request
from pathlib import Path
from typing import Any, Optional

from fastapi import FastAPI, HTTPException, Query, Request, Response
from fastapi.responses import JSONResponse, RedirectResponse
from pydantic import BaseModel

BASE_DIR = Path(__file__).resolve().parent
DATA_DIR = BASE_DIR / "data"
AUTH_DB_PATH = DATA_DIR / "auth-db.json"
QQ_OAUTH_PATH = DATA_DIR / "qq-oauth.json"

COOKIE_NAME = "simmc_session"
SESSION_DAYS = 30
PBKDF2_ITERATIONS = 260_000
USERNAME_RE = re.compile(r"^[A-Za-z0-9_\u4e00-\u9fa5]{2,20}$")
COLOR_RE = re.compile(r"^#[0-9a-fA-F]{6}$")
DRAW_KINDS = ("arrow", "line", "freehand", "emoji")
QQ_AUTHORIZE_URL = "https://graph.qq.com/oauth2.0/authorize"
QQ_TOKEN_URL = "https://graph.qq.com/oauth2.0/token"
QQ_ME_URL = "https://graph.qq.com/oauth2.0/me"
QQ_USERINFO_URL = "https://graph.qq.com/user/get_user_info"
OAUTH_STATE_MINUTES = 10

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
        qq_openid VARCHAR(64) DEFAULT NULL,
        qq_unionid VARCHAR(64) DEFAULT NULL,
        qq_nickname VARCHAR(64) DEFAULT NULL,
        qq_status ENUM('none', 'approved') NOT NULL DEFAULT 'none',
        qq_verified_at DATETIME DEFAULT NULL,
        qq_verified_by VARCHAR(32) DEFAULT NULL,
        role ENUM('guest', 'member', 'admin') NOT NULL DEFAULT 'guest',
        created_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
        updated_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
        last_login_at DATETIME DEFAULT NULL,
        UNIQUE KEY uq_users_username (username),
        UNIQUE KEY uq_users_qq (qq),
        UNIQUE KEY uq_users_qq_openid (qq_openid)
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
    CREATE TABLE IF NOT EXISTS oauth_states (
        state_hash CHAR(64) PRIMARY KEY,
        user_id INT UNSIGNED NOT NULL,
        next_path VARCHAR(255) NOT NULL DEFAULT '/',
        expires_at DATETIME NOT NULL,
        created_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
        KEY idx_oauth_expires (expires_at),
        CONSTRAINT fk_oauth_user FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE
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


# ---------------------------------------------------------------- config / db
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


def load_qq_config() -> dict:
    cfg = {
        "app_id": os.environ.get("QQ_APP_ID", ""),
        "app_key": os.environ.get("QQ_APP_KEY", ""),
        "redirect_uri": os.environ.get("QQ_REDIRECT_URI", ""),
        "public_base": os.environ.get("PUBLIC_BASE_URL", "http://120.46.205.192:44566"),
    }
    try:
        if QQ_OAUTH_PATH.exists():
            doc = json.loads(QQ_OAUTH_PATH.read_text(encoding="utf-8"))
            for k in cfg:
                if k in doc and doc[k] is not None and str(doc[k]).strip() != "":
                    cfg[k] = str(doc[k]).strip()
    except Exception as exc:  # noqa: BLE001
        print(f"[auth] bad qq-oauth.json: {exc}", flush=True)
    if not cfg["redirect_uri"]:
        cfg["redirect_uri"] = cfg["public_base"].rstrip("/") + "/auth-api/qq/oauth/callback"
    cfg["configured"] = bool(cfg.get("app_id") and cfg.get("app_key") and cfg.get("redirect_uri"))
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
            alters = [
                ("qq_openid", "ALTER TABLE users ADD COLUMN qq_openid VARCHAR(64) DEFAULT NULL AFTER qq"),
                ("qq_unionid", "ALTER TABLE users ADD COLUMN qq_unionid VARCHAR(64) DEFAULT NULL AFTER qq_openid"),
                ("qq_nickname", "ALTER TABLE users ADD COLUMN qq_nickname VARCHAR(64) DEFAULT NULL AFTER qq_unionid"),
                ("qq_status", "ALTER TABLE users ADD COLUMN qq_status ENUM('none','approved') NOT NULL DEFAULT 'none' AFTER qq_nickname"),
                ("qq_verified_at", "ALTER TABLE users ADD COLUMN qq_verified_at DATETIME DEFAULT NULL AFTER qq_status"),
                ("qq_verified_by", "ALTER TABLE users ADD COLUMN qq_verified_by VARCHAR(32) DEFAULT NULL AFTER qq_verified_at"),
            ]
            for name, ddl in alters:
                if name not in cols:
                    cur.execute(ddl)
            cur.execute("SHOW INDEX FROM users WHERE Key_name = 'uq_users_qq_openid'")
            if not cur.fetchone():
                cur.execute("ALTER TABLE users ADD UNIQUE KEY uq_users_qq_openid (qq_openid)")
        conn.commit()
    finally:
        conn.close()


# ---------------------------------------------------------------- helpers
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


USER_COLUMNS = (
    "id, username, qq, qq_openid, qq_unionid, qq_nickname, qq_status, "
    "UNIX_TIMESTAMP(qq_verified_at) * 1000 AS qq_verified_ms, qq_verified_by, role, "
    "UNIX_TIMESTAMP(created_at) * 1000 AS created_ms, "
    "UNIX_TIMESTAMP(last_login_at) * 1000 AS last_login_ms"
)
USER_COLUMNS_U = (
    "u.id, u.username, u.qq, u.qq_openid, u.qq_unionid, u.qq_nickname, u.qq_status, "
    "UNIX_TIMESTAMP(u.qq_verified_at) * 1000 AS qq_verified_ms, u.qq_verified_by, u.role, "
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


def decode_json_col(value: Any) -> Any:
    if isinstance(value, (bytes, bytearray)):
        value = value.decode("utf-8", "ignore")
    if isinstance(value, str):
        try:
            return json.loads(value)
        except Exception:  # noqa: BLE001
            return {}
    return value or {}


def user_public(row: dict, *, admin_view: bool = False) -> dict:
    out = {
        "id": row.get("id"),
        "username": row.get("username"),
        "qq_openid": row.get("qq_openid"),
        "qq_nickname": row.get("qq_nickname"),
        "qq_status": row.get("qq_status") or "none",
        "qq_verified_ms": row.get("qq_verified_ms"),
        "qq_verified_by": row.get("qq_verified_by"),
        "role": row.get("role"),
        "created_ms": row.get("created_ms"),
        "last_login_ms": row.get("last_login_ms"),
    }
    if admin_view:
        out["qq_unionid"] = row.get("qq_unionid")
    return out


def qq_verified(user: Optional[dict]) -> bool:
    if not user:
        return False
    if user.get("role") == "admin":
        return True
    return user.get("qq_status") == "approved" and bool(user.get("qq_openid"))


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
                f"SELECT {USER_COLUMNS_U} FROM sessions s JOIN users u ON u.id = s.user_id "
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
    if need_qq and not qq_verified(user):
        raise HTTPException(status_code=403, detail="请先通过 QQ 官方授权验证")
    if roles and user.get("role") not in roles:
        raise HTTPException(status_code=403, detail="仅成员及以上可查看" if roles == ("member", "admin") else "权限不足")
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
        key=COOKIE_NAME, value=token, max_age=SESSION_DAYS * 86400,
        httponly=True, samesite="lax", secure=False, path="/",
    )


def clear_session_cookie(response: Response) -> None:
    response.delete_cookie(COOKIE_NAME, path="/")


def err(status: int, message: str) -> JSONResponse:
    return JSONResponse({"ok": False, "error": message}, status_code=status)


def safe_next(value: Optional[str]) -> str:
    if not value or not isinstance(value, str):
        return "/"
    value = value.strip()
    if not value.startswith("/") or value.startswith("//") or "\r" in value or "\n" in value:
        return "/"
    return value[:255]


class RegisterIn(BaseModel):
    username: str
    password: str


class LoginIn(BaseModel):
    username: str
    password: str


class PasswordIn(BaseModel):
    old_password: str
    new_password: str


class RoleIn(BaseModel):
    user_id: int
    role: str


# ---------------------------------------------------------------- qq oauth helpers
def _http_json_or_query(url: str, timeout: int = 10) -> dict:
    req = urllib.request.Request(url, headers={"User-Agent": "simmc-auth/1.0", "Accept": "application/json"})
    with urllib.request.urlopen(req, timeout=timeout) as res:
        raw = res.read().decode("utf-8", "ignore")
    text = raw.strip()
    m = re.match(r"^callback\s*\(\s*(\{.*\})\s*\)\s*;?$", text, re.S)
    if m:
        text = m.group(1)
    try:
        data = json.loads(text)
        if isinstance(data, dict):
            return data
    except Exception:  # noqa: BLE001
        pass
    parsed = urllib.parse.parse_qs(text)
    return {k: v[0] for k, v in parsed.items() if v}


def qq_exchange_code(cfg: dict, code: str) -> dict:
    """Exchange QQ Connect authorization code -> openid + nickname."""
    params = urllib.parse.urlencode({
        "grant_type": "authorization_code",
        "client_id": cfg["app_id"],
        "client_secret": cfg["app_key"],
        "code": code,
        "redirect_uri": cfg["redirect_uri"],
        "fmt": "json",
    })
    token_doc = _http_json_or_query(f"{QQ_TOKEN_URL}?{params}")
    access_token = token_doc.get("access_token") or ""
    if not access_token:
        raise RuntimeError(f"token exchange failed: {token_doc.get('error_description') or token_doc}")
    me_params = urllib.parse.urlencode({"access_token": access_token, "fmt": "json"})
    me_doc = _http_json_or_query(f"{QQ_ME_URL}?{me_params}")
    openid = str(me_doc.get("openid") or "")
    if not openid:
        raise RuntimeError(f"openid missing: {me_doc}")
    unionid = str(me_doc.get("unionid") or "")
    info_params = urllib.parse.urlencode({
        "access_token": access_token,
        "oauth_consumer_key": cfg["app_id"],
        "openid": openid,
    })
    info_doc = _http_json_or_query(f"{QQ_USERINFO_URL}?{info_params}")
    nickname = ""
    if str(info_doc.get("ret")) == "0":
        nickname = str(info_doc.get("nickname") or "")
    return {"openid": openid, "unionid": unionid, "nickname": nickname}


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
    return {"ok": True, "mysql": version, "qq_oauth": load_qq_config()["configured"]}


@app.get("/auth-api/nginx-auth")
def nginx_auth(request: Request):
    try:
        user = current_user(request)
    except Exception:  # noqa: BLE001
        return Response(status_code=401)
    if not user or not qq_verified(user):
        return Response(status_code=401)
    return Response(status_code=204)


@app.get("/auth-api/me")
def me(request: Request):
    user = current_user(request)
    if not user:
        return err(401, "未登录")
    return {"ok": True, "user": user, "qq_oauth_configured": load_qq_config()["configured"]}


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
            "id": uid, "username": username, "qq_nickname": None, "qq_status": "none",
            "qq_verified_ms": None, "qq_verified_by": None, "role": "guest",
            "created_ms": int(time.time() * 1000), "last_login_ms": None,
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
        return {"ok": True, "user": user, "needs_qq": not qq_verified(user),
                "qq_oauth_configured": load_qq_config()["configured"]}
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
            cur.execute("UPDATE users SET password_hash = %s WHERE id = %s",
                        (hash_password(body.new_password), user["id"]))
        conn.commit()
        return {"ok": True}
    except Exception as exc:  # noqa: BLE001
        conn.rollback()
        return err(500, str(exc))
    finally:
        conn.close()


# ---------------------------------------------------------------- QQ Connect OAuth
@app.get("/auth-api/qq/oauth/start")
def qq_oauth_start(request: Request, next: str = Query(default="/")):
    user = current_user(request)
    if not user:
        return RedirectResponse("/login?next=" + urllib.parse.quote(safe_next(next), safe=""), status_code=302)
    if user.get("role") != "admin" and qq_verified(user):
        return RedirectResponse(safe_next(next), status_code=302)
    cfg = load_qq_config()
    if not cfg["configured"]:
        return RedirectResponse("/login?qq_error=not_configured", status_code=302)
    state = secrets.token_urlsafe(32)
    state_hash = sha256_hex(state)
    conn = db_conn()
    try:
        with conn.cursor() as cur:
            cur.execute("DELETE FROM oauth_states WHERE expires_at < NOW()")
            cur.execute(
                "INSERT INTO oauth_states(state_hash, user_id, next_path, expires_at) "
                "VALUES (%s, %s, %s, DATE_ADD(NOW(), INTERVAL %s MINUTE))",
                (state_hash, user["id"], safe_next(next), OAUTH_STATE_MINUTES),
            )
        conn.commit()
    except Exception as exc:  # noqa: BLE001
        conn.rollback()
        print(f"[qq-oauth] state store failed: {exc}", flush=True)
        return RedirectResponse("/login?qq_error=failed", status_code=302)
    finally:
        conn.close()
    query = urllib.parse.urlencode({
        "response_type": "code",
        "client_id": cfg["app_id"],
        "redirect_uri": cfg["redirect_uri"],
        "state": state,
        "scope": "get_user_info",
    })
    return RedirectResponse(f"{QQ_AUTHORIZE_URL}?{query}", status_code=302)


def _oauth_fail(reason: str) -> RedirectResponse:
    return RedirectResponse("/login?qq_error=" + urllib.parse.quote(reason), status_code=302)


@app.get("/auth-api/qq/oauth/callback")
def qq_oauth_callback(request: Request, code: str = Query(default=""), state: str = Query(default="")):
    if not state or len(state) > 200:
        return _oauth_fail("state")
    state_hash = sha256_hex(state)
    conn = db_conn()
    try:
        with conn.cursor() as cur:
            cur.execute(
                "SELECT user_id, next_path FROM oauth_states WHERE state_hash = %s AND expires_at > NOW()",
                (state_hash,),
            )
            st = cur.fetchone()
            cur.execute("DELETE FROM oauth_states WHERE state_hash = %s", (state_hash,))
        conn.commit()
    except Exception as exc:  # noqa: BLE001
        conn.rollback()
        print(f"[qq-oauth] state lookup failed: {exc}", flush=True)
        return _oauth_fail("state")
    finally:
        conn.close()
    if not st:
        return _oauth_fail("state")
    if not code:
        return _oauth_fail("denied")
    cfg = load_qq_config()
    if not cfg["configured"]:
        return _oauth_fail("not_configured")
    try:
        info = qq_exchange_code(cfg, code)
    except Exception as exc:  # noqa: BLE001
        print(f"[qq-oauth] exchange failed: {exc}", flush=True)
        return _oauth_fail("failed")
    openid = info["openid"].strip()
    if not openid or len(openid) > 64:
        return _oauth_fail("failed")
    nickname = (info.get("nickname") or "").strip()[:64]
    unionid = (info.get("unionid") or "").strip()[:64]
    conn = db_conn()
    try:
        with conn.cursor() as cur:
            cur.execute("SELECT id FROM users WHERE qq_openid = %s AND id <> %s", (openid, st["user_id"]))
            if cur.fetchone():
                return _oauth_fail("already_bound")
            cur.execute(
                "UPDATE users SET qq_openid = %s, qq_unionid = %s, qq_nickname = %s, "
                "qq_status = 'approved', qq_verified_at = NOW(), qq_verified_by = 'qq-oauth' WHERE id = %s",
                (openid, unionid or None, nickname or None, st["user_id"]),
            )
        conn.commit()
    except Exception as exc:  # noqa: BLE001
        conn.rollback()
        print(f"[qq-oauth] save failed: {exc}", flush=True)
        return _oauth_fail("failed")
    finally:
        conn.close()
    return RedirectResponse(safe_next(st.get("next_path") or "/"), status_code=302)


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
        return {"kind": kind, "color": color, "width": width, "emoji": emoji, "size": size, "geometry": geometry}, None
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
    # strategic board is member/admin only; guests cannot see its content
    require_user(request, need_qq=True, roles=("member", "admin"))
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
    user = require_user(request, need_qq=True, roles=("member", "admin"))
    conn = db_conn()
    try:
        with conn.cursor() as cur:
            if user["role"] == "admin":
                cur.execute(f"SELECT {LOG_COLUMNS} FROM drawing_logs ORDER BY id DESC LIMIT %s", (limit,))
            else:
                cur.execute(f"SELECT {LOG_COLUMNS} FROM drawing_logs WHERE user_id = %s ORDER BY id DESC LIMIT %s",
                            (user["id"], limit))
            rows = cur.fetchall()
        return {"ok": True, "logs": [log_public(r) for r in rows]}
    finally:
        conn.close()


# ---------------------------------------------------------------- admin
@app.get("/auth-api/admin/users")
def admin_users(request: Request):
    require_user(request, need_qq=False, roles=("admin",))
    conn = db_conn()
    try:
        with conn.cursor() as cur:
            cur.execute(f"SELECT {USER_COLUMNS} FROM users ORDER BY id ASC")
            rows = cur.fetchall()
        return {"ok": True, "users": [user_public(r, admin_view=True) for r in rows]}
    finally:
        conn.close()


@app.post("/auth-api/admin/set-role")
def admin_set_role(body: RoleIn, request: Request):
    admin = require_user(request, need_qq=False, roles=("admin",))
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
        return {"ok": True, "user": user_public(updated, admin_view=True)}
    except Exception as exc:  # noqa: BLE001
        conn.rollback()
        return err(500, str(exc))
    finally:
        conn.close()


def cli_create_admin(username: str, password: str) -> int:
    username = username.strip()
    if not USERNAME_RE.fullmatch(username) or len(password) < 6:
        print("invalid username or password", file=sys.stderr)
        return 2
    ensure_schema()
    conn = db_conn()
    try:
        with conn.cursor() as cur:
            cur.execute("SELECT id FROM users WHERE username = %s", (username,))
            row = cur.fetchone()
            if row:
                cur.execute("UPDATE users SET password_hash = %s, role = 'admin' WHERE id = %s",
                            (hash_password(password), row["id"]))
                action = "updated"
            else:
                cur.execute("INSERT INTO users(username, password_hash, role) VALUES (%s, %s, 'admin')",
                            (username, hash_password(password)))
                action = "created"
        conn.commit()
        print(f"admin {action}: {username}")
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
