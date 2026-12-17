"""Pydantic 请求模型。金额相关字段同时支持整数「分」与「元」，服务端统一为分。"""
from __future__ import annotations

from typing import Any

from pydantic import BaseModel, Field, field_validator


class LoginIn(BaseModel):
    mobile: str = Field(min_length=11, max_length=11)
    code: str = Field(min_length=4, max_length=6)
    name: str | None = Field(default=None, max_length=20)

    @field_validator("mobile")
    @classmethod
    def validate_mobile(cls, value: str) -> str:
        import re

        if not re.fullmatch(r"1[3-9]\d{9}", value):
            raise ValueError("请输入有效的 11 位手机号")
        return value


class RequestCodeIn(BaseModel):
    mobile: str = Field(min_length=11, max_length=11)

    @field_validator("mobile")
    @classmethod
    def validate_mobile(cls, value: str) -> str:
        import re

        if not re.fullmatch(r"1[3-9]\d{9}", value):
            raise ValueError("请输入有效的 11 位手机号")
        return value


class DemoLoginIn(BaseModel):
    person: str = "a"


class FamilyCreateIn(BaseModel):
    name: str = Field(min_length=2, max_length=20)
    default_visibility: str = "smart"


class FamilyUpdateIn(BaseModel):
    name: str | None = Field(default=None, min_length=2, max_length=20)
    default_visibility: str | None = None
    dnd_start: str | None = None
    dnd_end: str | None = None
    notify_push: bool | None = None
    notify_budget: bool | None = None
    notify_repay: bool | None = None
    notify_subscription: bool | None = None


class FamilyJoinIn(BaseModel):
    token: str = Field(min_length=4, max_length=80)
    default_visibility: str = "smart"


class AccountIn(BaseModel):
    alias: str = Field(min_length=1, max_length=30)
    type: str = "credit"
    tail_no: str | None = Field(default=None, max_length=4)
    repayment_day: int | None = Field(default=None, ge=1, le=31)
    bill_cents: int = Field(default=0, ge=0, le=10**12)
    color: str | None = None


class AccountUpdateIn(BaseModel):
    alias: str | None = Field(default=None, min_length=1, max_length=30)
    tail_no: str | None = Field(default=None, max_length=4)
    repayment_day: int | None = Field(default=None, ge=1, le=31)
    bill_cents: int | None = Field(default=None, ge=0, le=10**12)
    color: str | None = None


class TransactionIn(BaseModel):
    amount_cents: int | None = Field(default=None, ge=1, le=10**11)
    amount_yuan: float | None = Field(default=None, gt=0, le=10_000_000)
    direction: str = "expense"
    txn_date: str | None = None
    txn_time: str | None = None
    category_id: int | None = None
    category_code: str | None = None
    merchant: str = Field(default="", max_length=80)
    item: str = Field(default="", max_length=120)
    note: str = Field(default="", max_length=200)
    account_id: int | None = None
    source: str = "manual"
    visible_to_partner: bool | None = None
    client_txn_id: str | None = Field(default=None, max_length=80)
    force: bool = False


class TransactionUpdateIn(BaseModel):
    amount_cents: int | None = Field(default=None, ge=1)
    txn_date: str | None = None
    txn_time: str | None = None
    category_id: int | None = None
    merchant: str | None = Field(default=None, max_length=80)
    item: str | None = Field(default=None, max_length=120)
    note: str | None = Field(default=None, max_length=200)
    visible_to_partner: bool | None = None


class VoiceParseIn(BaseModel):
    text: str = Field(default="", max_length=120)
    client_parse_id: str | None = None


class ReviewItemIn(BaseModel):
    id: int
    category_id: int
    item: str | None = None


class ReviewIn(BaseModel):
    review_batch_id: str | None = None
    items: list[ReviewItemIn] = Field(default_factory=list, max_length=100)


class AgentRunIn(BaseModel):
    goal: str = Field(min_length=1, max_length=120)


class AgentMemoryIn(BaseModel):
    content: str = Field(min_length=1, max_length=120)


class BudgetCategoryIn(BaseModel):
    category_id: int
    amount_cents: int = Field(ge=0, le=10**11)


class BudgetIn(BaseModel):
    month: str | None = None
    total_cents: int = Field(ge=0, le=10**12)
    categories: list[BudgetCategoryIn] = Field(default_factory=list, max_length=30)


class QueryIn(BaseModel):
    text: str = Field(min_length=1, max_length=100)
    input: str = "text"


class ReminderActionIn(BaseModel):
    action: str


class SubscriptionActionIn(BaseModel):
    action: str


class ImportConfirmItem(BaseModel):
    raw_id: int
    category_id: int | None = None
    visible_to_partner: bool | None = None
    account_id: int | None = None


class ImportConfirmIn(BaseModel):
    item_ids: list[int] | None = None
    edits: list[ImportConfirmItem] = Field(default_factory=list)


class DeleteAccountIn(BaseModel):
    confirm: str


class GenericResponse(BaseModel):
    ok: bool = True
    data: dict[str, Any] | None = None
