"""现有确定性解析器（legacy）。大模型失败时回退到这里。"""
from __future__ import annotations

from .voice import _parse_voice_rules


def parse_voice(text: str, user_id: int) -> dict:
    result = _parse_voice_rules(text, user_id)
    result["engine"] = "legacy"
    draft = result.get("draft") or {}
    if draft.get("amount_yuan"):
        reason = "社交邀请" if any(word in (text or "") for word in ("朋友", "同事", "请客", "邀请")) else "个人需求"
        extract = {
            "action": draft.get("item") or "",
            "location": draft.get("merchant") or "",
            "amount": draft.get("amount_yuan"),
            "reason": reason,
        }
        result["extract"] = extract
        draft["extract"] = extract
    return result

