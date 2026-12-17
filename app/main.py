"""家和账房 HomeLedger · FastAPI 应用入口。"""
from __future__ import annotations

import csv
import io
import json
import secrets
import time
import uuid
import asyncio
from contextlib import asynccontextmanager
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from urllib.parse import quote

from fastapi import Depends, FastAPI, File, Form, HTTPException, Request, UploadFile
from fastapi.exceptions import RequestValidationError
from fastapi.responses import FileResponse, JSONResponse, Response
from fastapi.staticfiles import StaticFiles
from starlette.middleware.base import BaseHTTPMiddleware

from .config import APP_ENV, DEMO_MODE, DEMO_SMS_CODE, IS_PRODUCTION, SECRET_KEY, SEED_DEMO_DATA
from .db import db, init_schema
from .schemas import (
    AccountIn,
    AccountUpdateIn,
    AgentMemoryIn,
    AgentRunIn,
    BudgetIn,
    DeleteAccountIn,
    DemoLoginIn,
    FamilyCreateIn,
    FamilyJoinIn,
    FamilyUpdateIn,
    ImportConfirmIn,
    LoginIn,
    QueryIn,
    ReminderActionIn,
    RequestCodeIn,
    ReviewIn,
    SubscriptionActionIn,
    TransactionIn,
    TransactionUpdateIn,
    VoiceParseIn,
)
from .schemas.record import CorrectionIn as RecordCorrectionIn
from .security import create_token, get_current_user, get_family_context, rate_limit_login
from .services import dashboard as dashboard_service
from .services import agent, agent_scheduler, importer, llm, llm_parser, query as query_service, reminders as reminder_service, sms
from .services.ledger import (
    create_transaction,
    list_transactions,
    review_queue,
    serialize,
    update_transaction,
    visible_condition,
    void_transaction,
)
from .services.seed import seed_categories, seed_demo
from .services.text import display_month, month_key, shift_month

BASE_DIR = Path(__file__).resolve().parent
STATIC_DIR = BASE_DIR / "static"
APP_VERSION = "1.1.0"


@asynccontextmanager
async def lifespan(app: FastAPI):
    init_schema()
    if IS_PRODUCTION and (
        not SECRET_KEY
        or SECRET_KEY.startswith("home-ledger-local-demo")
        or SECRET_KEY.startswith("REPLACE_WITH")
        or len(SECRET_KEY) < 32
    ):
        raise RuntimeError("生产环境必须设置至少 32 字节的随机 HOMELEDGER_SECRET")
    with db() as conn:
        seed_categories(conn)
    if SEED_DEMO_DATA:
        seed_demo()
    stop_event = asyncio.Event()
    scheduler_task = asyncio.create_task(agent_scheduler.scheduler_loop(stop_event))
    try:
        yield
    finally:
        stop_event.set()
        scheduler_task.cancel()
        try:
            await scheduler_task
        except (asyncio.CancelledError, Exception):
            pass


app = FastAPI(
    title="家和账房 HomeLedger API",
    description="家庭财务 AI 管家 MVP：自动记账、双人协同、主动提醒、一句话查账。",
    version=APP_VERSION,
    lifespan=lifespan,
    docs_url="/api/docs",
    redoc_url=None,
    openapi_url="/api/openapi.json",
)


class SecurityMiddleware(BaseHTTPMiddleware):
    async def dispatch(self, request: Request, call_next):
        request_id = request.headers.get("x-request-id") or uuid.uuid4().hex[:16]
        started = time.perf_counter()
        response = await call_next(request)
        response.headers["X-Request-ID"] = request_id
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["X-Frame-Options"] = "DENY"
        response.headers["Referrer-Policy"] = "strict-origin-when-cross-origin"
        response.headers["Permissions-Policy"] = "camera=(self), microphone=(self), geolocation=()"
        response.headers["Content-Security-Policy"] = (
            "default-src 'self'; img-src 'self' data: blob:; style-src 'self' 'unsafe-inline'; "
            "script-src 'self'; connect-src 'self'; worker-src 'self'; manifest-src 'self'; "
            "base-uri 'self'; form-action 'self'"
        )
        if request.url.path.startswith("/api/"):
            response.headers["Cache-Control"] = "no-store"
        response.headers["X-Response-Time-Ms"] = str(round((time.perf_counter() - started) * 1000, 1))
        return response


app.add_middleware(SecurityMiddleware)


@app.exception_handler(HTTPException)
async def http_error_handler(request: Request, exc: HTTPException):
    detail = exc.detail
    if isinstance(detail, dict):
        body = {
            "code": detail.get("code", "HTTP_ERROR"),
            "message": detail.get("message", "请求未能完成"),
            "request_id": request.headers.get("x-request-id", ""),
            **{key: value for key, value in detail.items() if key not in {"code", "message"}},
        }
    else:
        body = {
            "code": f"HTTP_{exc.status_code}",
            "message": str(detail),
            "request_id": request.headers.get("x-request-id", ""),
        }
    return JSONResponse(status_code=exc.status_code, content=body, headers=exc.headers)


@app.exception_handler(RequestValidationError)
async def validation_error_handler(request: Request, exc: RequestValidationError):
    errors = []
    for error in exc.errors():
        errors.append({"field": ".".join(str(item) for item in error.get("loc", [])[1:]), "message": error.get("msg")})
    return JSONResponse(
        status_code=422,
        content={
            "code": "VALIDATION_ERROR",
            "message": errors[0]["message"] if errors else "请求参数不合法",
            "details": errors,
            "request_id": request.headers.get("x-request-id", ""),
        },
    )


@app.get("/api/health")
def health():
    return {
        "ok": True,
        "service": "home-ledger",
        "version": APP_VERSION,
        "env": APP_ENV,
        "llm_enabled": llm.enabled(),
        "llm_model": llm.info().get("model"),
    }


def public_user(user) -> dict:
    mobile = user["mobile"] if isinstance(user, dict) else user["mobile"]
    masked = mobile[:3] + "****" + mobile[-4:] if len(mobile) >= 11 else mobile
    return {
        "id": user["id"],
        "name": user["name"],
        "mobile": masked,
        "avatar_color": user["avatar_color"],
        "created_at": user["created_at"],
    }


def serialize_account(row) -> dict:
    return {
        "id": row["id"],
        "type": row["type"],
        "alias": row["alias"],
        "tail_no": row["tail_no"],
        "repayment_day": row["repayment_day"],
        "bill_cents": row["bill_cents"],
        "color": row["color"],
        "owner_user_id": row["owner_user_id"],
    }


def build_context(conn, user) -> dict:
    member = conn.execute(
        """SELECT fm.*, f.name AS family_name, f.invite_token, f.invite_expires_at,
                  f.default_visibility AS family_default_visibility, f.dnd_start, f.dnd_end,
                  f.notify_push, f.notify_budget, f.notify_repay, f.notify_subscription
           FROM family_members fm JOIN families f ON f.id = fm.family_id
           WHERE fm.user_id = ?""",
        (user["id"],),
    ).fetchone()
    if not member:
        return {"user": public_user(user), "family": None, "members": [], "partner": None, "accounts": [], "is_onboarded": False}
    members = conn.execute(
        """SELECT u.id, u.name, u.avatar_color, fm.role, fm.default_visibility, fm.joined_at
           FROM family_members fm JOIN users u ON u.id = fm.user_id
           WHERE fm.family_id = ? ORDER BY fm.role = 'owner' DESC, fm.id""",
        (member["family_id"],),
    ).fetchall()
    member_list = [dict(row) for row in members]
    accounts = conn.execute(
        "SELECT * FROM accounts WHERE family_id = ? ORDER BY id", (member["family_id"],)
    ).fetchall()
    unread = conn.execute(
        "SELECT COUNT(*) AS c FROM reminders WHERE family_id = ? AND status = 'pending'", (member["family_id"],)
    ).fetchone()["c"]
    return {
        "user": public_user(user),
        "family": {
            "id": member["family_id"],
            "name": member["family_name"],
            "role": member["role"],
            "invite_token": member["invite_token"],
            "invite_expires_at": member["invite_expires_at"],
            "default_visibility": member["default_visibility"],
            "family_default_visibility": member["family_default_visibility"],
            "dnd_start": member["dnd_start"],
            "dnd_end": member["dnd_end"],
            "notify_push": bool(member["notify_push"]),
            "notify_budget": bool(member["notify_budget"]),
            "notify_repay": bool(member["notify_repay"]),
            "notify_subscription": bool(member["notify_subscription"]),
            "max_members": 2,
        },
        "members": member_list,
        "partner": next((item for item in member_list if item["id"] != user["id"]), None),
        "accounts": [serialize_account(row) for row in accounts],
        "is_onboarded": True,
        "unread_reminders": unread,
    }


def _family_or_409(user):
    with db() as conn:
        member = conn.execute("SELECT family_id FROM family_members WHERE user_id = ?", (user["id"],)).fetchone()
    if not member:
        raise HTTPException(status_code=409, detail="尚未加入家庭空间")
    return member["family_id"]


# ---------------------------------------------------------------------------
# 认证与会话
# ---------------------------------------------------------------------------
@app.post("/api/v1/auth/request-code")
def request_login_code(payload: RequestCodeIn, request: Request):
    rate_limit_login(request, payload.mobile)
    with db() as conn:
        return sms.request_code(conn, payload.mobile)


@app.post("/api/v1/auth/login")
def login(payload: LoginIn, request: Request):
    rate_limit_login(request, payload.mobile)
    demo_code_ok = DEMO_MODE and payload.code == DEMO_SMS_CODE
    with db() as conn:
        if not demo_code_ok and not sms.verify_code(conn, payload.mobile, payload.code):
            raise HTTPException(status_code=401, detail="验证码不正确或已过期，请重新获取")
        user = conn.execute("SELECT * FROM users WHERE mobile = ? AND status = 'active'", (payload.mobile,)).fetchone()
        if user:
            user_id = user["id"]
        else:
            name = (payload.name or f"新用户{payload.mobile[-4:]}").strip()[:20]
            user_id = conn.execute(
                "INSERT INTO users(mobile, name, avatar_color, created_at) VALUES (?, ?, ?, ?)",
                (payload.mobile, name, "#0E6B4F", datetime.now(timezone.utc).isoformat(timespec="seconds")),
            ).lastrowid
            user = conn.execute("SELECT * FROM users WHERE id = ?", (user_id,)).fetchone()
        token = create_token(int(user_id))
        context = build_context(conn, dict(user))
    return {"token": token, **context}


@app.get("/api/v1/auth/demo")
def demo_login_get():
    if not DEMO_MODE:
        raise HTTPException(status_code=404, detail="演示登录未开启")
    return {"message": "请使用 POST /api/v1/auth/demo 并传入 person=a 或 person=b"}


@app.post("/api/v1/auth/demo")
def demo_login(payload: DemoLoginIn):
    if not DEMO_MODE:
        raise HTTPException(status_code=404, detail="演示登录未开启")
    mobile = "13800138000" if payload.person != "b" else "13900139000"
    with db() as conn:
        user = conn.execute("SELECT * FROM users WHERE mobile = ? AND status = 'active'", (mobile,)).fetchone()
        if not user:
            seed_demo()
            user = conn.execute("SELECT * FROM users WHERE mobile = ?", (mobile,)).fetchone()
        if not user:
            raise HTTPException(status_code=404, detail="演示账号不可用，请重启服务初始化演示数据")
        token = create_token(user["id"])
        context = build_context(conn, dict(user))
    return {"token": token, **context, "demo": True}


@app.get("/api/v1/auth/me")
def me(user: dict = Depends(get_current_user)):
    with db() as conn:
        return build_context(conn, user)


@app.post("/api/v1/auth/logout")
def logout():
    return {"ok": True}


# ---------------------------------------------------------------------------
# 家庭空间
# ---------------------------------------------------------------------------
@app.post("/api/v1/families")
def create_family(payload: FamilyCreateIn, user: dict = Depends(get_current_user)):
    if payload.default_visibility not in {"smart", "shared", "private"}:
        raise HTTPException(status_code=422, detail="默认共享规则不合法")
    with db() as conn:
        exists = conn.execute("SELECT 1 FROM family_members WHERE user_id = ?", (user["id"],)).fetchone()
        if exists:
            raise HTTPException(status_code=409, detail="你已经在一个家庭空间中")
        now = datetime.now(timezone.utc).isoformat(timespec="seconds")
        token = f"HOME-{secrets.token_urlsafe(9).upper()}"
        family_id = conn.execute(
            """INSERT INTO families(name, creator_id, invite_token, invite_expires_at,
                 default_visibility, created_at) VALUES (?, ?, ?, ?, ?, ?)""",
            (
                payload.name.strip(), user["id"], token,
                (datetime.now(timezone.utc) + timedelta(days=72)).isoformat(timespec="seconds"),
                payload.default_visibility, now,
            ),
        ).lastrowid
        conn.execute(
            """INSERT INTO family_members(family_id, user_id, role, default_visibility, joined_at)
               VALUES (?, ?, 'owner', ?, ?)""",
            (family_id, user["id"], payload.default_visibility, now),
        )
        conn.execute(
            "INSERT INTO audit_logs(user_id, family_id, action, object_type, detail, created_at) VALUES (?, ?, 'family_create', 'family', ?, ?)",
            (user["id"], family_id, payload.name, now),
        )
        return build_context(conn, user)


@app.get("/api/v1/families")
def family_home(family: dict = Depends(get_family_context)):
    with db() as conn:
        return build_context(conn, family["user"])


@app.patch("/api/v1/families")
def update_family(payload: FamilyUpdateIn, family: dict = Depends(get_family_context)):
    family_id = family["family_id"]
    user = family["user"]
    with db() as conn:
        fields: dict[str, object] = {}
        if payload.name is not None:
            if family["role"] != "owner":
                raise HTTPException(status_code=403, detail="只有家庭创建者可以修改家庭名称")
            fields["name"] = payload.name.strip()
        if payload.default_visibility is not None:
            if payload.default_visibility not in {"smart", "shared", "private"}:
                raise HTTPException(status_code=422, detail="默认共享规则不合法")
            conn.execute(
                "UPDATE family_members SET default_visibility = ? WHERE user_id = ?", (payload.default_visibility, user["id"])
            )
            fields["default_visibility"] = payload.default_visibility
        if payload.dnd_start is not None:
            fields["dnd_start"] = payload.dnd_start[:5]
        if payload.dnd_end is not None:
            fields["dnd_end"] = payload.dnd_end[:5]
        for key in ("notify_push", "notify_budget", "notify_repay", "notify_subscription"):
            value = getattr(payload, key)
            if value is not None:
                fields[key] = int(value)
        if fields:
            assignments = ", ".join(f"{key} = ?" for key in fields)
            conn.execute(f"UPDATE families SET {assignments} WHERE id = ?", [*fields.values(), family_id])
        return build_context(conn, user)


@app.post("/api/v1/families/invite")
def create_invite(family: dict = Depends(get_family_context)):
    token = f"HOME-{secrets.token_urlsafe(9).upper()}"
    expires = (datetime.now(timezone.utc) + timedelta(days=72)).isoformat(timespec="seconds")
    with db() as conn:
        conn.execute("UPDATE families SET invite_token = ?, invite_expires_at = ? WHERE id = ?", (token, expires, family["family_id"]))
        count = conn.execute("SELECT COUNT(*) AS c FROM family_members WHERE family_id = ?", (family["family_id"],)).fetchone()["c"]
    return {
        "token": token,
        "expires_at": expires,
        "invite_url": f"/?invite={token}",
        "members": count,
        "max_members": 2,
        "message": "把链接发给伴侣，72 小时内有效" if count < 2 else "本版本仅支持两人家庭，空间已满",
    }


@app.post("/api/v1/families/join")
def join_family(payload: FamilyJoinIn, user: dict = Depends(get_current_user)):
    with db() as conn:
        exists = conn.execute("SELECT 1 FROM family_members WHERE user_id = ?", (user["id"],)).fetchone()
        if exists:
            raise HTTPException(status_code=409, detail="你已经在一个家庭空间中")
        family = conn.execute("SELECT * FROM families WHERE invite_token = ?", (payload.token.strip(),)).fetchone()
        if not family:
            raise HTTPException(status_code=404, detail="邀请链接不存在或已失效")
        if family["invite_expires_at"]:
            try:
                expires = datetime.fromisoformat(family["invite_expires_at"].replace("Z", "+00:00"))
                if expires.tzinfo is None:
                    expires = expires.replace(tzinfo=timezone.utc)
                if expires < datetime.now(timezone.utc):
                    raise HTTPException(status_code=409, detail="邀请链接已过期，请让伴侣重新生成")
            except ValueError:
                pass
        count = conn.execute("SELECT COUNT(*) AS c FROM family_members WHERE family_id = ?", (family["id"],)).fetchone()["c"]
        if count >= 2:
            raise HTTPException(status_code=409, detail="本版本仅支持两人家庭，空间已满")
        now = datetime.now(timezone.utc).isoformat(timespec="seconds")
        conn.execute(
            """INSERT INTO family_members(family_id, user_id, role, default_visibility, joined_at)
               VALUES (?, ?, 'member', ?, ?)""",
            (family["id"], user["id"], payload.default_visibility, now),
        )
        # 一次性邀请：加入后立即轮换 token
        conn.execute(
            "UPDATE families SET invite_token = ?, invite_expires_at = ? WHERE id = ?",
            (f"HOME-{secrets.token_urlsafe(9).upper()}", (datetime.now(timezone.utc) + timedelta(days=72)).isoformat(timespec="seconds"), family["id"]),
        )
        conn.execute(
            "INSERT INTO audit_logs(user_id, family_id, action, object_type, created_at) VALUES (?, ?, 'family_join', 'family', ?)",
            (user["id"], family["id"], now),
        )
        return build_context(conn, user)


@app.post("/api/v1/families/leave")
def leave_family(family: dict = Depends(get_family_context)):
    with db() as conn:
        members = conn.execute("SELECT * FROM family_members WHERE family_id = ?", (family["family_id"],)).fetchall()
        if len(members) == 1:
            conn.execute("DELETE FROM families WHERE id = ?", (family["family_id"],))
        else:
            conn.execute("DELETE FROM family_members WHERE user_id = ?", (family["user"]["id"],))
            if family["role"] == "owner":
                partner = next((row for row in members if row["user_id"] != family["user"]["id"]), None)
                if partner:
                    conn.execute("UPDATE families SET creator_id = ? WHERE id = ?", (partner["user_id"], family["family_id"]))
                    conn.execute("UPDATE family_members SET role = 'owner' WHERE user_id = ?", (partner["user_id"],))
        conn.execute(
            "INSERT INTO audit_logs(user_id, family_id, action, object_type, created_at) VALUES (?, ?, 'family_leave', 'family', datetime('now'))",
            (family["user"]["id"], family["family_id"]),
        )
    return {"ok": True, "message": "已退出家庭空间。你的个人账目仍归你所有。"}


# ---------------------------------------------------------------------------
# 账户 / 负债
# ---------------------------------------------------------------------------
@app.get("/api/v1/accounts")
def accounts(family: dict = Depends(get_family_context)):
    with db() as conn:
        rows = conn.execute("SELECT * FROM accounts WHERE family_id = ? ORDER BY id", (family["family_id"],)).fetchall()
        return {"items": [serialize_account(row) for row in rows]}


@app.post("/api/v1/accounts")
def add_account(payload: AccountIn, family: dict = Depends(get_family_context)):
    if payload.type not in {"credit", "huabei", "debit", "wallet"}:
        raise HTTPException(status_code=422, detail="账户类型不合法")
    if payload.tail_no and not payload.tail_no.isdigit():
        raise HTTPException(status_code=422, detail="卡号尾号应为 4 位数字")
    with db() as conn:
        cur = conn.execute(
            """INSERT INTO accounts(family_id, owner_user_id, type, alias, tail_no, repayment_day,
                 bill_cents, color, created_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, datetime('now'))""",
            (
                family["family_id"], family["user"]["id"], payload.type, payload.alias.strip(),
                payload.tail_no, payload.repayment_day, payload.bill_cents,
                payload.color or "#1D5C48",
            ),
        )
        row = conn.execute("SELECT * FROM accounts WHERE id = ?", (cur.lastrowid,)).fetchone()
        return serialize_account(row)


@app.patch("/api/v1/accounts/{account_id}")
def update_account(account_id: int, payload: AccountUpdateIn, family: dict = Depends(get_family_context)):
    with db() as conn:
        row = conn.execute("SELECT * FROM accounts WHERE id = ? AND family_id = ?", (account_id, family["family_id"])).fetchone()
        if not row:
            raise HTTPException(status_code=404, detail="账户不存在")
        if row["owner_user_id"] != family["user"]["id"]:
            raise HTTPException(status_code=403, detail="只能修改自己的账户")
        fields: dict[str, object] = {}
        for key in ("alias", "tail_no", "repayment_day", "bill_cents", "color"):
            value = getattr(payload, key)
            if value is not None:
                fields[key] = value
        if not fields:
            return serialize_account(row)
        assignments = ", ".join(f"{key} = ?" for key in fields)
        conn.execute(f"UPDATE accounts SET {assignments} WHERE id = ?", [*fields.values(), account_id])
        return serialize_account(conn.execute("SELECT * FROM accounts WHERE id = ?", (account_id,)).fetchone())


@app.delete("/api/v1/accounts/{account_id}")
def delete_account(account_id: int, family: dict = Depends(get_family_context)):
    with db() as conn:
        row = conn.execute("SELECT * FROM accounts WHERE id = ? AND family_id = ?", (account_id, family["family_id"])).fetchone()
        if not row:
            raise HTTPException(status_code=404, detail="账户不存在")
        if row["owner_user_id"] != family["user"]["id"]:
            raise HTTPException(status_code=403, detail="只能删除自己的账户")
        used = conn.execute("SELECT 1 FROM transactions WHERE account_id = ? LIMIT 1", (account_id,)).fetchone()
        if used:
            raise HTTPException(status_code=409, detail="该账户已有账目，不能删除；可以把账单金额改为 0")
        conn.execute("DELETE FROM accounts WHERE id = ?", (account_id,))
        return {"ok": True}


# ---------------------------------------------------------------------------
# 账目
# ---------------------------------------------------------------------------
def _validate_month(month: str | None) -> str | None:
    if not month:
        return None
    if len(month) != 7 or month[4] != "-" or not (month[:4] + month[5:]).isdigit():
        raise HTTPException(status_code=422, detail="月份格式应为 YYYY-MM")
    return month


@app.get("/api/v1/transactions")
def transactions(
    month: str | None = None,
    category_id: int | None = None,
    owner_id: int | None = None,
    direction: str | None = None,
    q: str | None = None,
    visibility: str | None = None,
    scope: str = "family",
    limit: int = 50,
    offset: int = 0,
    family: dict = Depends(get_family_context),
):
    month = _validate_month(month)
    with db() as conn:
        result = list_transactions(
            conn,
            family_id=family["family_id"],
            viewer_id=family["user"]["id"],
            month=month,
            category_id=category_id,
            owner_id=owner_id,
            direction=direction,
            q=q,
            visibility=visibility,
            scope=scope,
            limit=limit,
            offset=offset,
        )
        return {**result, "month": month or month_key(), "viewer_id": family["user"]["id"]}


@app.post("/api/v1/transactions")
def add_transaction(payload: TransactionIn, family: dict = Depends(get_family_context)):
    with db() as conn:
        result = create_transaction(
            conn,
            user=family["user"],
            family=family,
            amount_cents=payload.amount_cents,
            amount_yuan=payload.amount_yuan,
            direction=payload.direction,
            txn_date=payload.txn_date,
            txn_time=payload.txn_time,
            category_id=payload.category_id,
            category_code=payload.category_code,
            merchant=payload.merchant,
            item=payload.item,
            note=payload.note,
            account_id=payload.account_id,
            source=payload.source if payload.source in {"manual", "voice", "photo"} else "manual",
            visible_to_partner=payload.visible_to_partner,
            client_txn_id=payload.client_txn_id,
            force=payload.force,
        )
        if not result.get("idempotent"):
            reminder_service.on_transaction_created(
                conn, family["family_id"], family["user"]["id"], result["transaction"]["txn_date"]
            )
        return {**result, "message": "已经记下这一笔" if not result.get("idempotent") else "这笔账已经记过了"}


@app.patch("/api/v1/transactions/{txn_id}")
def edit_transaction(txn_id: int, payload: TransactionUpdateIn, family: dict = Depends(get_family_context)):
    with db() as conn:
        result = update_transaction(
            conn,
            user=family["user"],
            family=family,
            txn_id=txn_id,
            updates=payload.model_dump(exclude_unset=True),
        )
        reminder_service.check_budgets(conn, family["family_id"], result["transaction"]["txn_date"][:7], family["user"]["id"])
        return result


@app.delete("/api/v1/transactions/{txn_id}")
def remove_transaction(txn_id: int, family: dict = Depends(get_family_context)):
    with db() as conn:
        void_transaction(conn, user=family["user"], family=family, txn_id=txn_id)
    return {"ok": True, "message": "已删除并红冲，预算会在下次刷新时更新"}


@app.post("/api/v1/transactions/voice-parse")
def voice_parse(payload: VoiceParseIn, family: dict = Depends(get_family_context)):
    return llm_parser.parse_voice(payload.text, family["user"]["id"], family["family_id"])


@app.post("/api/v1/transactions/voice-corrections")
def save_voice_correction(payload: RecordCorrectionIn, family: dict = Depends(get_family_context)):
    original = payload.original.model_dump(mode="json")
    corrected = payload.corrected.model_dump(mode="json")
    if original == corrected:
        return {"ok": True, "saved": False}
    with db() as conn:
        correction_id = llm_parser.save_correction(
            conn,
            user_id=family["user"]["id"],
            family_id=family["family_id"],
            source_text=payload.source_text,
            original=original,
            corrected=corrected,
        )
    return {"ok": True, "saved": True, "id": correction_id}


@app.get("/api/v1/transactions/review-queue")
def transaction_review_queue(limit: int = 30, family: dict = Depends(get_family_context)):
    with db() as conn:
        items = review_queue(conn, family_id=family["family_id"], user_id=family["user"]["id"], limit=limit)
    return {"items": items, "total": len(items)}


@app.post("/api/v1/transactions/review")
def review_transactions(payload: ReviewIn, family: dict = Depends(get_family_context)):
    updated = 0
    with db() as conn:
        for item in payload.items:
            row = conn.execute(
                "SELECT * FROM transactions WHERE id = ? AND family_id = ? AND owner_user_id = ?",
                (item.id, family["family_id"], family["user"]["id"]),
            ).fetchone()
            if not row:
                continue
            update_transaction(
                conn,
                user=family["user"],
                family=family,
                txn_id=item.id,
                updates={"category_id": item.category_id, "item": item.item} if item.item else {"category_id": item.category_id},
            )
            updated += 1
    return {"updated": updated, "message": f"已处理 {updated} 笔"}


@app.get("/api/v1/transactions/export")
def export_transactions(family: dict = Depends(get_family_context)):
    with db() as conn:
        rows = conn.execute(
            f"""SELECT t.*, c.name AS category_name, u.name AS owner_name
                FROM transactions t LEFT JOIN categories c ON c.id = t.category_id
                JOIN users u ON u.id = t.owner_user_id
                WHERE t.family_id = ? AND t.status = 'active' AND {visible_condition(family['user']['id'])}
                ORDER BY t.txn_date DESC, t.id DESC""",
            (family["family_id"],),
        ).fetchall()
    output = io.StringIO()
    writer = csv.writer(output, lineterminator="\n")
    writer.writerow(["日期", "时间", "收支", "金额(元)", "商家", "商品/事由", "分类", "成员", "对伴侣可见", "来源"])
    for row in rows:
        writer.writerow([
            row["txn_date"], row["txn_time"], "支出" if row["direction"] == "expense" else "收入",
            f"{row['amount_cents'] / 100:.2f}", row["merchant"], row["item"],
            row["category_name"] or "其他", row["owner_name"], "是" if row["visible_to_partner"] else "否", row["source"],
        ])
    content = "\ufeff" + output.getvalue()
    filename = quote(f"家和账房_账目导出_{date.today().isoformat()}.csv")
    return Response(
        content=content,
        media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": f"attachment; filename*=UTF-8''{filename}"},
    )


# ---------------------------------------------------------------------------
# 看板与预算
# ---------------------------------------------------------------------------
@app.get("/api/v1/dashboard/summary")
def dashboard_summary(month: str | None = None, family: dict = Depends(get_family_context)):
    month = _validate_month(month)
    with db() as conn:
        return dashboard_service.get_dashboard(conn, family=family, month=month)


@app.get("/api/v1/budgets")
def get_budgets(month: str | None = None, family: dict = Depends(get_family_context)):
    month = _validate_month(month) or month_key()
    with db() as conn:
        rows = conn.execute(
            """SELECT b.*, c.name, c.icon, c.color FROM budgets b
               LEFT JOIN categories c ON c.id = b.category_id
               WHERE b.family_id = ? AND b.month = ? ORDER BY b.category_id = 0 DESC""",
            (family["family_id"], month),
        ).fetchall()
        total = next((row["amount_cents"] for row in rows if row["category_id"] == 0), 0)
        spent = conn.execute(
            """SELECT COALESCE(SUM(amount_cents),0) AS amount FROM transactions
               WHERE family_id = ? AND status = 'active' AND direction = 'expense' AND substr(txn_date,1,7) = ?""",
            (family["family_id"], month),
        ).fetchone()["amount"]
        cat_rows = []
        for row in rows:
            if row["category_id"] == 0:
                continue
            cat_spent = conn.execute(
                f"""SELECT COALESCE(SUM(t.amount_cents),0) AS amount FROM transactions t
                   WHERE t.family_id = ? AND t.status = 'active' AND t.direction = 'expense'
                     AND t.category_id = ? AND substr(t.txn_date,1,7) = ?
                     AND {visible_condition(family['user']['id'])}""",
                (family["family_id"], row["category_id"], month),
            ).fetchone()["amount"]
            cat_rows.append({
                "category_id": row["category_id"], "name": row["name"], "icon": row["icon"], "color": row["color"],
                "amount_cents": row["amount_cents"], "spent_cents": int(cat_spent),
                "pct": round(cat_spent / row["amount_cents"] * 100, 1) if row["amount_cents"] else 0,
            })
    return {
        "month": month,
        "label": display_month(month),
        "total_cents": total,
        "spent_cents": int(spent),
        "remaining_cents": max(total - int(spent), 0) if total else 0,
        "pct": round(spent / total * 100, 1) if total else 0,
        "categories": cat_rows,
    }


@app.put("/api/v1/budgets")
def set_budgets(payload: BudgetIn, family: dict = Depends(get_family_context)):
    month = _validate_month(payload.month) or month_key()
    with db() as conn:
        now = datetime.now(timezone.utc).isoformat(timespec="seconds")
        conn.execute(
            """INSERT INTO budgets(family_id, month, category_id, amount_cents, updated_at)
               VALUES (?, ?, 0, ?, ?)
               ON CONFLICT(family_id, month, category_id) DO UPDATE SET
                 amount_cents = excluded.amount_cents, updated_at = excluded.updated_at""",
            (family["family_id"], month, payload.total_cents, now),
        )
        conn.execute(
            "DELETE FROM budgets WHERE family_id = ? AND month = ? AND category_id != 0",
            (family["family_id"], month),
        )
        for item in payload.categories:
            category = conn.execute("SELECT id FROM categories WHERE id = ? AND direction = 'expense'", (item.category_id,)).fetchone()
            if not category:
                raise HTTPException(status_code=422, detail="预算分类不存在")
            conn.execute(
                """INSERT INTO budgets(family_id, month, category_id, amount_cents, updated_at)
                   VALUES (?, ?, ?, ?, ?) ON CONFLICT(family_id, month, category_id) DO UPDATE SET
                   amount_cents = excluded.amount_cents, updated_at = excluded.updated_at""",
                (family["family_id"], month, item.category_id, item.amount_cents, now),
            )
        reminder_service.check_budgets(conn, family["family_id"], month, family["user"]["id"])
        conn.execute(
            "INSERT INTO audit_logs(user_id, family_id, action, object_type, detail, created_at) VALUES (?, ?, 'budget_set', 'budget', ?, ?)",
            (family["user"]["id"], family["family_id"], json.dumps({"month": month, "total": payload.total_cents}), now),
        )
    return get_budgets(month=month, family=family)


# ---------------------------------------------------------------------------
# 提醒 / 订阅
# ---------------------------------------------------------------------------
@app.get("/api/v1/reminders")
def list_reminders(status: str = "all", family: dict = Depends(get_family_context)):
    where = ["family_id = ?"]
    params: list = [family["family_id"]]
    if status != "all":
        where.append("status = ?")
        params.append(status)
    with db() as conn:
        rows = conn.execute(
            f"""SELECT * FROM reminders WHERE {' AND '.join(where)}
                ORDER BY status = 'pending' DESC,
                         CASE WHEN severity = 'high' THEN 0 ELSE 1 END,
                         CASE type WHEN 'repayment' THEN 0 WHEN 'subscription' THEN 1 WHEN 'budget' THEN 2 ELSE 3 END,
                         created_at DESC, id DESC""",
            params,
        ).fetchall()
        counts = {
            "pending": conn.execute("SELECT COUNT(*) AS c FROM reminders WHERE family_id = ? AND status = 'pending'", (family["family_id"],)).fetchone()["c"],
            "done": conn.execute("SELECT COUNT(*) AS c FROM reminders WHERE family_id = ? AND status = 'done'", (family["family_id"],)).fetchone()["c"],
            "ignored": conn.execute("SELECT COUNT(*) AS c FROM reminders WHERE family_id = ? AND status IN ('ignored','muted')", (family["family_id"],)).fetchone()["c"],
        }
        items = [reminder_service.serialize_reminder(row) for row in rows]
    groups = {"repayment": [], "budget": [], "subscription": [], "insight": []}
    for item in items:
        groups.setdefault(item["type"], []).append(item)
    return {"items": items, "counts": counts, "groups": groups, "unread": counts["pending"]}


@app.post("/api/v1/reminders/scan")
def scan_reminders(family: dict = Depends(get_family_context)):
    with db() as conn:
        result = reminder_service.scan_all(conn, family["family_id"], family["user"]["id"])
    return {"ok": True, "created": result, "message": "已完成一次检查"}


@app.post("/api/v1/reminders/read-all")
def read_all_reminders(family: dict = Depends(get_family_context)):
    with db() as conn:
        conn.execute(
            "UPDATE reminders SET status = 'read', read_at = datetime('now') WHERE family_id = ? AND status = 'pending'",
            (family["family_id"],),
        )
    return {"ok": True}


@app.post("/api/v1/reminders/{reminder_id}/action")
def reminder_action(reminder_id: int, payload: ReminderActionIn, family: dict = Depends(get_family_context)):
    mapping = {"read": "read", "done": "done", "ignore": "ignored", "mute": "muted"}
    if payload.action not in mapping:
        raise HTTPException(status_code=422, detail="不支持的提醒操作")
    with db() as conn:
        row = conn.execute(
            "SELECT * FROM reminders WHERE id = ? AND family_id = ?", (reminder_id, family["family_id"])
        ).fetchone()
        if not row:
            raise HTTPException(status_code=404, detail="提醒不存在")
        conn.execute(
            "UPDATE reminders SET status = ?, read_at = COALESCE(read_at, datetime('now')) WHERE id = ?",
            (mapping[payload.action], reminder_id),
        )
        if payload.action == "mute" and row["type"] == "subscription":
            conn.execute("UPDATE subscriptions SET status = 'dismissed' WHERE family_id = ? AND status = 'candidate'", (family["family_id"],))
    return {"ok": True, "status": mapping[payload.action]}


@app.get("/api/v1/subscriptions")
def subscriptions(family: dict = Depends(get_family_context)):
    with db() as conn:
        rows = conn.execute(
            "SELECT * FROM subscriptions WHERE family_id = ? AND status != 'dismissed' ORDER BY status = 'candidate' DESC, amount_cents DESC",
            (family["family_id"],),
        ).fetchall()
    items = [
        {
            "id": row["id"], "merchant": row["merchant"], "amount_cents": row["amount_cents"],
            "cadence": row["cadence"], "last_date": row["last_date"], "status": row["status"],
            "source": row["source"],
        }
        for row in rows
    ]
    return {"items": items, "monthly_total_cents": sum(item["amount_cents"] for item in items if item["cadence"] == "monthly")}


@app.post("/api/v1/subscriptions/{subscription_id}/action")
def subscription_action(subscription_id: int, payload: SubscriptionActionIn, family: dict = Depends(get_family_context)):
    if payload.action not in {"subscribed", "dismissed"}:
        raise HTTPException(status_code=422, detail="操作不合法")
    with db() as conn:
        row = conn.execute(
            "SELECT * FROM subscriptions WHERE id = ? AND family_id = ?", (subscription_id, family["family_id"])
        ).fetchone()
        if not row:
            raise HTTPException(status_code=404, detail="订阅不存在")
        conn.execute("UPDATE subscriptions SET status = ? WHERE id = ?", (payload.action, subscription_id))
    return {"ok": True, "status": payload.action}


# ---------------------------------------------------------------------------
# 一句话查账
# ---------------------------------------------------------------------------
@app.get("/api/v1/query/suggestions")
def query_suggestions():
    return {"suggestions": query_service.SUGGESTIONS}


@app.post("/api/v1/query/ask")
def ask(payload: QueryIn, family: dict = Depends(get_family_context)):
    started = time.perf_counter()
    with db() as conn:
        result = query_service.answer_question(conn, family=family, text=payload.text)
        latency = int((time.perf_counter() - started) * 1000)
        query_service.log_query(
            conn,
            user_id=family["user"]["id"],
            family_id=family["family_id"],
            text=payload.text,
            result=result,
            latency_ms=latency,
        )
    return {**result, "latency_ms": latency, "question": payload.text}


# ---------------------------------------------------------------------------
# 家庭财务 Agent
# ---------------------------------------------------------------------------
@app.post("/api/v1/agent/run")
def agent_run(payload: AgentRunIn, family: dict = Depends(get_family_context)):
    with db() as conn:
        return agent.run_agent(conn, family=family, goal=payload.goal)


@app.get("/api/v1/agent/memories")
def agent_memories(family: dict = Depends(get_family_context)):
    with db() as conn:
        return {
            "memories": agent.list_memories(
                conn, family_id=family["family_id"], user_id=family["user"]["id"]
            )
        }


@app.post("/api/v1/agent/memories")
def add_agent_memory(payload: AgentMemoryIn, family: dict = Depends(get_family_context)):
    with db() as conn:
        memory = agent.add_memory(
            conn,
            family_id=family["family_id"],
            user_id=family["user"]["id"],
            content=payload.content,
        )
    return {"memory": memory}


@app.delete("/api/v1/agent/memories/{memory_id}")
def delete_agent_memory(memory_id: int, family: dict = Depends(get_family_context)):
    with db() as conn:
        agent.delete_memory(
            conn,
            family_id=family["family_id"],
            user_id=family["user"]["id"],
            memory_id=memory_id,
        )
    return {"ok": True}


# ---------------------------------------------------------------------------
# 账单导入
# ---------------------------------------------------------------------------
@app.post("/api/v1/imports/upload")
async def upload_import(
    file: UploadFile = File(...),
    client_batch_id: str | None = Form(default=None),
    family: dict = Depends(get_family_context),
):
    content = await file.read()
    items, errors, source = importer.parse_upload(content, file.filename or "bill.csv")
    with db() as conn:
        batch = importer.create_batch(
            conn,
            user=family["user"],
            family=family,
            filename=file.filename or "bill.csv",
            items=items,
            errors=errors,
            source=source,
            client_batch_id=client_batch_id,
        )
    return batch


@app.post("/api/v1/imports/sample")
def sample_import(family: dict = Depends(get_family_context)):
    content = importer.sample_csv().encode("utf-8")
    items, errors, source = importer.parse_upload(content, "微信支付账单_示例.csv")
    with db() as conn:
        batch = importer.create_batch(
            conn,
            user=family["user"],
            family=family,
            filename="微信支付账单_示例.csv",
            items=items,
            errors=errors,
            source=source,
            client_batch_id=f"sample-{uuid.uuid4().hex}",
        )
    return batch


@app.get("/api/v1/imports/template")
def import_template():
    content = "\ufeff" + importer.sample_csv()
    return Response(
        content=content,
        media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": "attachment; filename*=UTF-8''wechat-sample.csv"},
    )


@app.get("/api/v1/imports/{batch_id}")
def import_batch(batch_id: int, family: dict = Depends(get_family_context)):
    with db() as conn:
        return importer.get_batch(conn, batch_id=batch_id, family_id=family["family_id"])


@app.post("/api/v1/imports/{batch_id}/confirm")
def confirm_import(batch_id: int, payload: ImportConfirmIn, family: dict = Depends(get_family_context)):
    with db() as conn:
        result = importer.confirm_batch(
            conn,
            user=family["user"],
            family=family,
            batch_id=batch_id,
            item_ids=payload.item_ids,
            edits=[item.model_dump() for item in payload.edits],
        )
        if result.get("transaction_ids"):
            reminder_counts = reminder_service.on_transactions_imported(
                conn, family["family_id"], family["user"]["id"], result["transaction_ids"]
            )
            new_reminders = sum(reminder_counts.values())
            result["reminders_created"] = reminder_counts
            if new_reminders:
                result["message"] = f"{result['message']}，新增 {new_reminders} 条提醒"
    return result


# ---------------------------------------------------------------------------
# 设置 / 数据主体权利
# ---------------------------------------------------------------------------
@app.get("/api/v1/meta")
def meta():
    with db() as conn:
        cats = conn.execute("SELECT id, code, name, icon, color, direction FROM categories ORDER BY sort").fetchall()
    return {
        "categories": [dict(row) for row in cats],
        "accounts": [
            {"value": "credit", "label": "信用卡"},
            {"value": "huabei", "label": "花呗/白条"},
            {"value": "debit", "label": "储蓄卡"},
            {"value": "wallet", "label": "电子钱包"},
        ],
        "sources": [
            {"value": "import", "label": "账单导入"},
            {"value": "voice", "label": "语音记账"},
            {"value": "photo", "label": "拍照/小票"},
            {"value": "manual", "label": "手动记账"},
        ],
        "demo_mode": DEMO_MODE,
        "demo_code": DEMO_SMS_CODE if DEMO_MODE else None,
        "llm": llm.info(),
        "version": APP_VERSION,
        "privacy_note": "金额与账目只用于家庭内部记账。MVP 不接支付通道，不代扣、不代还。",
    }


@app.delete("/api/v1/me")
def delete_me(payload: DeleteAccountIn, user: dict = Depends(get_current_user)):
    if payload.confirm.strip() != "注销":
        raise HTTPException(status_code=422, detail="请输入「注销」以确认")
    with db() as conn:
        member = conn.execute("SELECT * FROM family_members WHERE user_id = ?", (user["id"],)).fetchone()
        if member:
            others = conn.execute(
                "SELECT * FROM family_members WHERE family_id = ? AND user_id != ?", (member["family_id"], user["id"])
            ).fetchall()
            if others:
                if member["role"] == "owner":
                    conn.execute("UPDATE families SET creator_id = ? WHERE id = ?", (others[0]["user_id"], member["family_id"]))
                    conn.execute("UPDATE family_members SET role = 'owner' WHERE user_id = ?", (others[0]["user_id"],))
                conn.execute("DELETE FROM family_members WHERE user_id = ?", (user["id"],))
            else:
                conn.execute("DELETE FROM families WHERE id = ?", (member["family_id"],))
        conn.execute("DELETE FROM merchant_rules WHERE user_id = ?", (user["id"],))
        conn.execute("DELETE FROM counterparty_fingerprints WHERE user_id = ?", (user["id"],))
        conn.execute(
            "UPDATE users SET mobile = ?, name = '已注销用户', status = 'deleted' WHERE id = ?",
            (f"deleted-{user['id']}-{int(time.time())}", user["id"]),
        )
        conn.execute(
            "INSERT INTO audit_logs(user_id, action, object_type, detail, created_at) VALUES (?, 'account_delete', 'user', '已匿名化', datetime('now'))",
            (user["id"],),
        )
    return {"ok": True, "message": "账号已注销，个人身份信息已匿名化"}


# ---------------------------------------------------------------------------
# 静态资源与 PWA
# ---------------------------------------------------------------------------
@app.get("/sw.js", include_in_schema=False)
def service_worker():
    return FileResponse(STATIC_DIR / "sw.js", media_type="application/javascript", headers={"Service-Worker-Allowed": "/"})


@app.get("/manifest.webmanifest", include_in_schema=False)
def manifest():
    return FileResponse(STATIC_DIR / "manifest.webmanifest", media_type="application/manifest+json")


@app.get("/favicon.svg", include_in_schema=False)
def favicon():
    return FileResponse(STATIC_DIR / "favicon.svg", media_type="image/svg+xml")


@app.get("/", include_in_schema=False)
@app.get("/join", include_in_schema=False)
def index():
    return FileResponse(STATIC_DIR / "index.html")


app.mount("/static", StaticFiles(directory=STATIC_DIR), name="static")
