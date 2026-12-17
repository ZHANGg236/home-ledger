"""轻量 Bearer Token 与登录限频。"""
from __future__ import annotations

import base64
import hashlib
import hmac
import json
import time
from collections import defaultdict, deque

from fastapi import Depends, Header, HTTPException, Request, status

from .config import SECRET_KEY, TOKEN_TTL_HOURS
from .db import db

_LOGIN_ATTEMPTS: dict[str, deque[float]] = defaultdict(deque)


def _b64encode(raw: bytes) -> str:
    return base64.urlsafe_b64encode(raw).rstrip(b"=").decode("ascii")


def _b64decode(value: str) -> bytes:
    padding = "=" * (-len(value) % 4)
    return base64.urlsafe_b64decode(value + padding)


def create_token(user_id: int) -> str:
    payload = {"uid": user_id, "exp": int(time.time()) + TOKEN_TTL_HOURS * 3600}
    body = _b64encode(json.dumps(payload, separators=(",", ":")).encode("utf-8"))
    signature = hmac.new(SECRET_KEY.encode("utf-8"), body.encode("ascii"), hashlib.sha256).digest()
    return f"{body}.{_b64encode(signature)}"


def decode_token(token: str) -> int | None:
    try:
        body, signature = token.split(".", 1)
        expected = hmac.new(SECRET_KEY.encode("utf-8"), body.encode("ascii"), hashlib.sha256).digest()
        if not hmac.compare_digest(expected, _b64decode(signature)):
            return None
        payload = json.loads(_b64decode(body))
        if int(payload.get("exp", 0)) < time.time():
            return None
        return int(payload["uid"])
    except Exception:
        return None


def bearer_token(authorization: str | None = Header(default=None)) -> str:
    if not authorization or not authorization.lower().startswith("bearer "):
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="请先登录")
    return authorization.split(" ", 1)[1].strip()


def get_current_user(token: str = Depends(bearer_token)) -> dict:
    user_id = decode_token(token)
    if not user_id:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="登录状态已失效，请重新登录")
    with db() as conn:
        user = conn.execute("SELECT * FROM users WHERE id = ? AND status = 'active'", (user_id,)).fetchone()
        if not user:
            raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="账号不存在")
        return dict(user)


def get_family_context(user: dict = Depends(get_current_user)) -> dict:
    with db() as conn:
        member = conn.execute(
            """SELECT fm.*, f.name AS family_name, f.invite_token, f.default_visibility AS family_default_visibility,
                      f.dnd_start, f.dnd_end, f.notify_push, f.notify_budget, f.notify_repay,
                      f.notify_subscription, f.invite_expires_at
               FROM family_members fm JOIN families f ON f.id = fm.family_id
               WHERE fm.user_id = ?""",
            (user["id"],),
        ).fetchone()
        if not member:
            raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="尚未加入家庭空间")
        members = conn.execute(
            """SELECT u.id, u.name, u.avatar_color, fm.role, fm.default_visibility, fm.joined_at
               FROM family_members fm JOIN users u ON u.id = fm.user_id
               WHERE fm.family_id = ? ORDER BY fm.role = 'owner' DESC, fm.id""",
            (member["family_id"],),
        ).fetchall()
    return {
        "user": user,
        "family_id": member["family_id"],
        "family_name": member["family_name"],
        "role": member["role"],
        "member": dict(member),
        "members": [dict(row) for row in members],
        "partner": next((dict(row) for row in members if row["id"] != user["id"]), None),
    }


def rate_limit_login(request: Request, mobile: str) -> None:
    """同一 IP 的验证码尝试限频，避免暴力破解。"""
    key = request.client.host if request.client else "unknown"
    now = time.time()
    attempts = _LOGIN_ATTEMPTS[key]
    while attempts and now - attempts[0] > 60:
        attempts.popleft()
    if len(attempts) >= 8:
        raise HTTPException(status_code=429, detail="尝试次数过多，请 1 分钟后再试")
    attempts.append(now)
