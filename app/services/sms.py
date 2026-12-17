"""短信验证码：开发固定码 + 生产通用 webhook 通道。

生产环境不绑定具体短信供应商，而是 POST 到自建桥接服务：
    { "mobile": "...", "code": "123456", "scene": "login", "expires_minutes": 5 }
桥接服务负责调用阿里云/腾讯云短信并完成模板合规。这样核心应用不依赖某一家云厂商。
"""
from __future__ import annotations

import hashlib
import hmac
import json
import secrets
import urllib.error
import urllib.request
from datetime import datetime, timedelta, timezone

from fastapi import HTTPException

from ..config import (
    DEMO_MODE,
    DEMO_SMS_CODE,
    SECRET_KEY,
    SMS_CODE_TTL_MINUTES,
    SMS_DAILY_LIMIT,
    SMS_RESEND_SECONDS,
    SMS_WEBHOOK_SECRET,
    SMS_WEBHOOK_URL,
)


def _hash(mobile: str, code: str) -> str:
    key = (SMS_WEBHOOK_SECRET or SECRET_KEY).encode("utf-8")
    return hmac.new(key, f"{mobile}:{code}".encode("utf-8"), hashlib.sha256).hexdigest()


def _send_webhook(mobile: str, code: str) -> None:
    if not SMS_WEBHOOK_URL:
        raise HTTPException(
            status_code=503,
            detail="短信通道未配置。生产环境请设置 HOMELEDGER_SMS_WEBHOOK_URL 与 HOMELEDGER_SMS_WEBHOOK_SECRET。",
        )
    payload = json.dumps(
        {"mobile": mobile, "code": code, "scene": "login", "expires_minutes": SMS_CODE_TTL_MINUTES},
        ensure_ascii=False,
    ).encode("utf-8")
    signature = hmac.new(
        (SMS_WEBHOOK_SECRET or SECRET_KEY).encode("utf-8"), payload, hashlib.sha256
    ).hexdigest()
    request = urllib.request.Request(
        SMS_WEBHOOK_URL,
        data=payload,
        method="POST",
        headers={
            "Content-Type": "application/json; charset=utf-8",
            "X-HomeLedger-Signature": signature,
        },
    )
    try:
        with urllib.request.urlopen(request, timeout=8) as response:
            if not 200 <= response.status < 300:
                raise HTTPException(status_code=502, detail="短信服务返回异常，请稍后重试")
    except (urllib.error.URLError, TimeoutError, OSError) as exc:
        raise HTTPException(status_code=502, detail="短信服务暂时不可用，请稍后重试") from exc


def request_code(conn, mobile: str) -> dict:
    now = datetime.now(timezone.utc)
    if DEMO_MODE:
        # 演示模式不发真实短信，直接返回固定验证码；生产必须关闭。
        return {"ok": True, "demo": True, "demo_code": DEMO_SMS_CODE, "expires_in": SMS_CODE_TTL_MINUTES * 60}
    recent = conn.execute(
        "SELECT created_at FROM sms_codes WHERE mobile = ? ORDER BY id DESC LIMIT 1", (mobile,)
    ).fetchone()
    if recent:
        last = datetime.fromisoformat(recent["created_at"])
        if (now - last).total_seconds() < SMS_RESEND_SECONDS:
            wait = int(SMS_RESEND_SECONDS - (now - last).total_seconds())
            raise HTTPException(status_code=429, detail=f"发送太频繁，请 {wait} 秒后再试")
    day_ago = (now - timedelta(days=1)).isoformat()
    daily = conn.execute(
        "SELECT COUNT(*) AS c FROM sms_codes WHERE mobile = ? AND created_at >= ?", (mobile, day_ago)
    ).fetchone()["c"]
    if daily >= SMS_DAILY_LIMIT:
        raise HTTPException(status_code=429, detail="今日验证码发送次数已达上限")

    code = f"{secrets.randbelow(1_000_000):06d}"
    expires = now + timedelta(minutes=SMS_CODE_TTL_MINUTES)
    cursor = conn.execute(
        "INSERT INTO sms_codes(mobile, code_hash, expires_at, created_at) VALUES (?, ?, ?, ?)",
        (mobile, _hash(mobile, code), expires.isoformat(), now.isoformat()),
    )
    try:
        _send_webhook(mobile, code)
    except Exception:
        conn.execute("DELETE FROM sms_codes WHERE id = ?", (cursor.lastrowid,))
        raise
    conn.execute("DELETE FROM sms_codes WHERE created_at < ?", ((now - timedelta(days=7)).isoformat(),))
    return {"ok": True, "expires_in": SMS_CODE_TTL_MINUTES * 60, "resend_in": SMS_RESEND_SECONDS}


def verify_code(conn, mobile: str, code: str) -> bool:
    now = datetime.now(timezone.utc)
    row = conn.execute(
        """SELECT * FROM sms_codes
           WHERE mobile = ? AND used = 0
           ORDER BY id DESC LIMIT 1""",
        (mobile,),
    ).fetchone()
    if not row:
        return False
    try:
        expires = datetime.fromisoformat(row["expires_at"])
    except ValueError:
        return False
    if expires < now or row["attempts"] >= 5:
        conn.execute("UPDATE sms_codes SET used = 1 WHERE id = ?", (row["id"],))
        return False
    if not hmac.compare_digest(row["code_hash"], _hash(mobile, code)):
        conn.execute("UPDATE sms_codes SET attempts = attempts + 1 WHERE id = ?", (row["id"],))
        return False
    conn.execute("UPDATE sms_codes SET used = 1 WHERE id = ?", (row["id"],))
    return True
