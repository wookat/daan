"""Zalize 统一账号（account.zalize.com）SSO 接入：JWT/JWKS 离线验签 + 可选绑定。

流程（双通道兼容）：
1. 推荐（中心站官方接入模式）：H5 浏览器带 credentials:'include' 直调
   account.zalize.com/api/auth/token 换取短命 EdDSA JWT，随 POST /api/auth/sso
   提交 {token}，后端用本地缓存的 JWKS 公钥零网络延迟离线验签。
2. 兼容回退（旧版缓存客户端）：不带 token 时读取 .zalize.com Cookie 向中心站换票再验签。
按邮箱找到/创建本地账号并签发本站 Bearer token。原邮箱/手机号+密码登录不受影响。
"""
import logging
import secrets
import sqlite3
import time

import httpx
import jwt as pyjwt
from fastapi import APIRouter, Body, Header, HTTPException, Request

from app import db
from app.api.auth import _issue_token, _user_payload, client_ip, hash_password, rate_limit, require_user

router = APIRouter(prefix="/api/auth")
logger = logging.getLogger(__name__)

ACCOUNT_ORIGIN = "https://account.zalize.com"
KAOGONG_ORIGIN = "https://kaogong.zalize.com"
JWT_ISSUER = ACCOUNT_ORIGIN
JWT_AUDIENCE = "zalize"
_JWKS_TTL = 3600

_jwks_cache: dict = {"client": None, "at": 0.0}


def _jwks_client():
    now = time.time()
    if _jwks_cache["client"] is None or now - _jwks_cache["at"] > _JWKS_TTL:
        _jwks_cache["client"] = pyjwt.PyJWKClient(f"{ACCOUNT_ORIGIN}/api/auth/jwks", cache_keys=True)
        _jwks_cache["at"] = now
    return _jwks_cache["client"]


def _init_binding_table(conn):
    if db._is_ensured(conn, "zalize_bindings"):
        return
    conn.execute(
        """CREATE TABLE IF NOT EXISTS zalize_bindings (
            email TEXT PRIMARY KEY,
            user_id INTEGER NOT NULL,
            created_at REAL NOT NULL
        )"""
    )
    conn.execute("CREATE INDEX IF NOT EXISTS idx_zb_uid ON zalize_bindings(user_id)")
    db._mark_ensured(conn, "zalize_bindings")


def _cookie_names(cookie: str | None) -> list[str]:
    """仅提取 Cookie 名称用于故障诊断日志，绝不记录 Cookie 值。"""
    if not cookie:
        return []
    return [part.split("=", 1)[0].strip() for part in cookie.split(";") if "=" in part][:12]


def _verify_central_jwt(token: str) -> tuple[str, bool]:
    """JWKS 本地验签 EdDSA JWT -> (email, email_verified)。"""
    try:
        key = _jwks_client().get_signing_key_from_jwt(token)
        claims = pyjwt.decode(
            token, key.key, algorithms=["EdDSA"], audience=JWT_AUDIENCE, issuer=JWT_ISSUER
        )
    except pyjwt.PyJWKClientConnectionError:
        logger.warning("zalize sso jwks upstream unreachable", exc_info=True)
        raise HTTPException(502, "统一账号服务暂不可用，请稍后再试或使用邮箱密码登录") from None
    except Exception:
        logger.warning("zalize sso jwt verification failed", exc_info=True)
        raise HTTPException(401, "统一账号登录状态已失效，请重新登录") from None
    email = str(claims.get("email") or "").strip().lower()
    if not email:
        raise HTTPException(401, "该统一账号未绑定邮箱，请先在 Zalize 补充邮箱")
    return email, claims.get("email_verified") is True


def _central_identity(cookie: str | None, jwt_token: str | None = None) -> tuple[str, bool]:
    """直传 JWT 优先；未传时回退用中心站 Cookie 换 JWT -> JWKS 验签 -> (email, email_verified)。"""
    if jwt_token:
        return _verify_central_jwt(jwt_token)
    if not cookie or "better-auth.session_token" not in cookie:
        raise HTTPException(401, "未登录 Zalize 统一账号")
    try:
        r = httpx.get(
            f"{ACCOUNT_ORIGIN}/api/auth/token",
            headers={"cookie": cookie, "origin": KAOGONG_ORIGIN, "accept": "application/json"},
            timeout=8,
        )
    except Exception:
        logger.warning("zalize sso token exchange failed", exc_info=True)
        raise HTTPException(502, "统一账号服务暂不可用，请稍后再试") from None
    if r.status_code >= 500:
        logger.warning("zalize sso token exchange upstream error status=%s cookies=%s", r.status_code, _cookie_names(cookie))
        raise HTTPException(502, "统一账号服务暂不可用，请稍后再试或使用邮箱密码登录")
    if r.status_code != 200:
        logger.warning("zalize sso token exchange rejected status=%s cookies=%s", r.status_code, _cookie_names(cookie))
        raise HTTPException(401, "未登录 Zalize 统一账号")
    try:
        token = (r.json() or {}).get("token")
    except ValueError:
        token = None
    if not token:
        logger.warning("zalize sso token exchange empty token cookies=%s", _cookie_names(cookie))
        raise HTTPException(401, "未登录 Zalize 统一账号")
    return _verify_central_jwt(token)


def _central_email(cookie: str | None) -> str:
    """兼容旧调用签名：中心站 Cookie -> 换 JWT -> JWKS 本地验签 -> email。"""
    return _central_identity(cookie)[0]


def _extract_token(body: dict | None, x_zalize_token: str | None) -> str | None:
    raw = (body or {}).get("token") if isinstance(body, dict) else None
    tok = str(raw or x_zalize_token or "").strip()
    return tok or None


@router.post("/sso")
def api_sso(
    request: Request,
    body: dict | None = Body(default=None),
    cookie: str | None = Header(None),
    x_zalize_token: str | None = Header(None),
):
    """Zalize 统一账号登录：已绑定/曾 SSO 的邮箱命中原账号，否则关联已验证同邮箱本地账号或创建新账号。"""
    rate_limit(f"sso:{client_ip(request)}", 20, 300)
    email, email_verified = _central_identity(cookie, _extract_token(body, x_zalize_token))
    conn = db.get_conn()
    try:
        _init_binding_table(conn)
        row = None
        b = conn.execute("SELECT user_id FROM zalize_bindings WHERE email=?", (email,)).fetchone()
        if b:
            row = conn.execute("SELECT * FROM users WHERE id=?", (b["user_id"],)).fetchone()
        if not row and email_verified:
            # 邮箱经中心站验证通过时，自动关联已用同邮箱本地注册的账号，避免产生双号割裂数据
            local_row = conn.execute("SELECT * FROM users WHERE phone=?", (email,)).fetchone()
            if local_row:
                conn.execute(
                    "INSERT OR REPLACE INTO zalize_bindings (email, user_id, created_at) VALUES (?,?,?)",
                    (email, local_row["id"], time.time()),
                )
                row = local_row
        if not row:
            nickname = "考友" + email.split("@")[0][:8]
            try:
                cur = conn.execute(
                    "INSERT INTO users (phone, password_hash, nickname, created_at) VALUES (?,?,?,?)",
                    (f"za:{email}", hash_password(secrets.token_urlsafe(24)), nickname, time.time()),
                )
                conn.execute(
                    "INSERT OR REPLACE INTO zalize_bindings (email, user_id, created_at) VALUES (?,?,?)",
                    (email, cur.lastrowid, time.time()),
                )
                row = conn.execute("SELECT * FROM users WHERE id=?", (cur.lastrowid,)).fetchone()
            except sqlite3.IntegrityError:
                conn.rollback()
                b = conn.execute("SELECT user_id FROM zalize_bindings WHERE email=?", (email,)).fetchone()
                if b:
                    row = conn.execute("SELECT * FROM users WHERE id=?", (b["user_id"],)).fetchone()
                if not row:
                    row = conn.execute("SELECT * FROM users WHERE phone=?", (f"za:{email}",)).fetchone()
                if not row:
                    logger.warning("zalize sso concurrent user init conflict for email=%s", email)
                    raise HTTPException(409, "登录初始化繁忙，请稍后重试") from None
        token = _issue_token(conn, row["id"])
        conn.commit()
    finally:
        conn.close()
    return {"token": token, "user": _user_payload(row)}


@router.post("/bind-zalize")
def api_bind_zalize(
    request: Request,
    body: dict | None = Body(default=None),
    cookie: str | None = Header(None),
    x_zalize_token: str | None = Header(None),
    authorization: str | None = Header(None),
):
    """把 Zalize 统一账号绑定到当前已登录的账号（可选绑定，幂等）。"""
    rate_limit(f"sso:{client_ip(request)}", 20, 300)
    user = require_user(authorization)
    email, _ = _central_identity(cookie, _extract_token(body, x_zalize_token))
    conn = db.get_conn()
    try:
        _init_binding_table(conn)
        b = conn.execute("SELECT user_id FROM zalize_bindings WHERE email=?", (email,)).fetchone()
        if b and b["user_id"] != user["id"]:
            raise HTTPException(409, "该 Zalize 账号已绑定其他账号")
        conn.execute(
            "INSERT OR REPLACE INTO zalize_bindings (email, user_id, created_at) VALUES (?,?,?)",
            (email, user["id"], time.time()),
        )
        conn.commit()
    finally:
        conn.close()
    return {"ok": True, "email": email}
