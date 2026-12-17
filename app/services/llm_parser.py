"""LLM 语音解析：严格 JSON + corrections prompt 前缀 + legacy 兜底。"""
from __future__ import annotations

import json
import re
from datetime import date, datetime, timedelta
from decimal import Decimal, InvalidOperation

from pydantic import ValidationError

from ..db import db
from ..schemas.record import RecordExtract
from . import legacy_parser, llm
from .categories import classify
from .text import mask_text, normalize_text, yuan_to_cents
from .voice import (
    _complete_sentence,
    _extract_amounts,
    _extract_date,
    _extract_period,
    _expense_type,
    _missing_fields,
    _sanitize,
)

SOCIAL_WORDS = ("朋友", "同事", "请客", "邀请")


def _reason_for(text: str) -> str:
    """规则写死：只有这四类词才是社交邀请，其余一律个人需求。"""
    return "社交邀请" if any(word in text for word in SOCIAL_WORDS) else "个人需求"


def _text_score(left: str, right: str) -> float:
    a = normalize_text(left)
    b = normalize_text(right)
    if not a or not b:
        return 0.0
    if a == b:
        return 1.0
    left_pairs = {a[i:i + 2] for i in range(max(len(a) - 1, 1))}
    right_pairs = {b[i:i + 2] for i in range(max(len(b) - 1, 1))}
    if not left_pairs or not right_pairs:
        return 0.0
    return len(left_pairs & right_pairs) / len(left_pairs | right_pairs)


def _recent_corrections(conn, *, user_id: int, family_id: int, text: str) -> list[dict]:
    rows = conn.execute(
        """SELECT source_text, original_json, corrected_json FROM corrections
           WHERE user_id = ? AND family_id = ? ORDER BY id DESC LIMIT 30""",
        (user_id, family_id),
    ).fetchall()
    ranked = []
    for row in rows:
        score = _text_score(text, row["source_text"])
        if score >= 0.15:
            try:
                ranked.append({
                    "score": score,
                    "source_text": row["source_text"],
                    "corrected": json.loads(row["corrected_json"]),
                })
            except json.JSONDecodeError:
                continue
    ranked.sort(key=lambda item: item["score"], reverse=True)
    return ranked[:3]


def _correction_prefix(corrections: list[dict]) -> str:
    if not corrections:
        return ""
    lines = ["最近纠正（只作参考，不要覆盖当前原话）："]
    for item in corrections:
        lines.append(f"输入：{item['source_text']}")
        lines.append(f"正确：{json.dumps(item['corrected'], ensure_ascii=False)}")
    return "\n".join(lines) + "\n\n"


def _log(user_id: int, text: str, result: dict) -> None:
    with db() as conn:
        conn.execute(
            """INSERT INTO voice_parse_logs(user_id, text_masked, slots_json, is_multi, missing_json, created_at)
               VALUES (?, ?, ?, 0, ?, datetime('now'))""",
            (
                user_id,
                mask_text(text or ""),
                json.dumps(
                    {**(result.get("draft") or {}), "engine": result.get("engine", "")},
                    ensure_ascii=False,
                ),
                json.dumps(result.get("missing", []), ensure_ascii=False),
            ),
        )


def _parse_llm(text: str, user_id: int, family_id: int) -> dict:
    original = text.strip()[:100]
    if not original:
        raise llm.LLMError("empty text")
    candidates, _ = _extract_amounts(_sanitize(original))
    if not candidates:
        raise llm.LLMError("no amount candidate")
    unit_amounts = re.findall(r"[0-9]+(?:\.[0-9]{1,2})?\s*(?:元|块钱|块)", _sanitize(original))
    event_count = len(re.findall(r"(买|吃|喝|打车|花了|付了|消费|点|订|充|开通|订阅|续费)", original))
    if len(unit_amounts) >= 2 and (event_count >= 2 or re.search(r"[，,；;].*[，,；;]", original)):
        raise llm.LLMError("multiple transactions")

    with db() as conn:
        corrections = _recent_corrections(conn, user_id=user_id, family_id=family_id, text=original)
        prefix = _correction_prefix(corrections)
        system = """你是家庭语音记账解析器。
只输出一个 JSON 对象，不要 Markdown，不要解释，不要输出多余字段。
字段必须严格是：
{
  "action": "做了什么/买了什么，例如 吃海底捞、买咖啡",
  "location": "地点或商家，未知则空字符串",
  "amount": 数字，单位元，必须来自用户原话,
  "reason": "社交邀请" 或 "个人需求"
}
reason 规则：仅当原句出现“朋友/同事/请客/邀请”时填“社交邀请”，否则填“个人需求”。
不要脑补用户没说的事；金额不确定时 amount 仍按原话数字输出。"""
        user = (
            f"当前时间戳：{datetime.now().astimezone().isoformat(timespec='seconds')}\n\n"
            f"{prefix}"
            f"当前语音：{original}"
        )
        data = llm.chat_json(system, user)
        extract = RecordExtract.model_validate(data)
        # 规则权威：不接受模型自行推断 reason。
        extract = extract.model_copy(update={"reason": _reason_for(original)})

        amount_cents = yuan_to_cents(extract.amount)
        allowed = {yuan_to_cents(value) for value, _ in candidates}
        if amount_cents not in allowed:
            raise llm.LLMError("amount mismatch")

        direction = "income" if any(word in original for word in ("收入", "工资", "奖金", "报销", "退款", "收到")) else "expense"
        merchant = extract.location[:80]
        action = extract.action[:120]
        category = classify(
            conn,
            user_id=user_id,
            merchant=merchant,
            item=action,
            direction=direction,
            source="voice",
        )
        category_dict = {
            "id": category["id"],
            "code": category["code"],
            "name": category["name"],
            "icon": category["icon"],
            "color": category["color"],
            "confidence": category.get("confidence", 0.95),
            "source": "llm",
            "candidates": category.get("candidates", []),
        }
        expense_type = _expense_type(category_dict)
        day = _extract_date(original)
        period, period_time = _extract_period(original)
        note = extract.reason
        missing = _missing_fields(amount_cents, action, expense_type)
        complete = _complete_sentence(
            item=action,
            merchant=merchant,
            amount_cents=amount_cents,
            direction=direction,
            category=category_dict,
            txn_date=day,
            period=period,
            note=note,
            note_source="rule",
        )
    return {
        "status": "draft",
        "message": "模型已解析，请确认。" if not missing else "模型已解析，请补齐待确认字段。",
        "missing": missing,
        "draft": {
            "amount_yuan": float(extract.amount),
            "amount_cents": amount_cents,
            "item": action,
            "purpose": action,
            "expense_type": expense_type,
            "merchant": merchant,
            "note": note,
            "reason": note,
            "reason_source": "rule",
            "brand": None,
            "category": category_dict,
            "direction": direction,
            "txn_date": day.isoformat(),
            "txn_time": period_time,
            "period": period,
            "complete_sentence": complete,
            "confidence": 0.95,
            "warning": "",
            "extract": extract.model_dump(mode="json"),
        },
        "extract": extract.model_dump(mode="json"),
        "candidates": [],
        "raw_text": mask_text(original),
        "engine": "llm",
    }


def parse_voice(text: str, user_id: int, family_id: int | None = None) -> dict:
    if family_id is None:
        with db() as conn:
            row = conn.execute("SELECT family_id FROM family_members WHERE user_id = ?", (user_id,)).fetchone()
            family_id = int(row["family_id"]) if row else 0
    try:
        result = _parse_llm(text or "", user_id, family_id)
        _log(user_id, text or "", result)
        return result
    except Exception as exc:
        result = legacy_parser.parse_voice(text or "", user_id)
        result["engine"] = "legacy"
        result["fallback_reason"] = type(exc).__name__
        _log(user_id, text or "", result)
        return result


def save_correction(conn, *, user_id: int, family_id: int, source_text: str, original: dict, corrected: dict) -> int:
    now = datetime.now().astimezone().isoformat(timespec="seconds")
    cursor = conn.execute(
        """INSERT INTO corrections(user_id, family_id, source_text, original_json, corrected_json, created_at)
           VALUES (?, ?, ?, ?, ?, ?)""",
        (
            user_id,
            family_id,
            source_text[:300],
            json.dumps(original, ensure_ascii=False),
            json.dumps(corrected, ensure_ascii=False),
            now,
        ),
    )
    return int(cursor.lastrowid)
