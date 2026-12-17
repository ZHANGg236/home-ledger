"""语音记账的严格输出模型。"""
from __future__ import annotations

from decimal import Decimal
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator


class RecordExtract(BaseModel):
    model_config = ConfigDict(extra="forbid")

    action: str = Field(min_length=1, max_length=120)
    location: str = Field(default="", max_length=80)
    amount: Decimal = Field(gt=0, le=10_000_000)
    reason: Literal["社交邀请", "个人需求"]

    @field_validator("action", "location")
    @classmethod
    def strip_text(cls, value: str) -> str:
        return value.strip()


class CorrectionIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    source_text: str = Field(min_length=1, max_length=300)
    original: RecordExtract
    corrected: RecordExtract
