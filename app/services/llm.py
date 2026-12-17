"""OpenAI 兼容大模型客户端。

只做「理解/规划」，不做金额计算。任何超时、HTTP 错误、非 JSON、字段不合法
都会抛异常，由上层回退到原有确定性业务逻辑。
"""
from __future__ import annotations

import json
import re
import urllib.error
import urllib.request

from ..config import (
    LLM_API_KEY,
    LLM_BASE_URL,
    LLM_ENABLED,
    LLM_MAX_TOKENS,
    LLM_MODEL,
    LLM_TIMEOUT_SECONDS,
)


class LLMError(RuntimeError):
    pass


class LLMDisabled(LLMError):
    pass


def enabled() -> bool:
    return bool(LLM_ENABLED and LLM_API_KEY)


def info() -> dict:
    return {
        "enabled": enabled(),
        "model": LLM_MODEL if enabled() else None,
        "base_url": LLM_BASE_URL if enabled() else None,
    }


def _post(payload: dict, *, with_json_mode: bool) -> dict:
    body = dict(payload)
    if with_json_mode:
        body["response_format"] = {"type": "json_object"}
    request = urllib.request.Request(
        f"{LLM_BASE_URL.rstrip('/')}/chat/completions",
        data=json.dumps(body, ensure_ascii=False).encode("utf-8"),
        method="POST",
        headers={
            "Content-Type": "application/json; charset=utf-8",
            "Authorization": f"Bearer {LLM_API_KEY}",
        },
    )
    try:
        with urllib.request.urlopen(request, timeout=LLM_TIMEOUT_SECONDS) as response:
            raw = response.read().decode("utf-8")
    except urllib.error.HTTPError as exc:
        detail = exc.read().decode("utf-8", errors="replace")[:500]
        raise LLMError(f"HTTP {exc.code}: {detail}") from exc
    except (urllib.error.URLError, TimeoutError, OSError) as exc:
        raise LLMError(f"network: {exc}") from exc
    try:
        data = json.loads(raw)
        content = data["choices"][0]["message"]["content"]
    except (KeyError, IndexError, TypeError, json.JSONDecodeError) as exc:
        raise LLMError("invalid chat completion response") from exc
    if isinstance(content, list):
        content = "".join(part.get("text", "") for part in content if isinstance(part, dict))
    if not isinstance(content, str) or not content.strip():
        raise LLMError("empty model content")
    return _parse_json(content)


def _parse_json(content: str) -> dict:
    text = content.strip()
    text = re.sub(r"^```(?:json)?\s*", "", text, flags=re.I)
    text = re.sub(r"\s*```$", "", text)
    start = text.find("{")
    end = text.rfind("}")
    if start < 0 or end <= start:
        raise LLMError("model did not return a JSON object")
    try:
        value = json.loads(text[start:end + 1])
    except json.JSONDecodeError as exc:
        raise LLMError("invalid JSON from model") from exc
    if not isinstance(value, dict):
        raise LLMError("model JSON is not an object")
    return value


def chat_json(system: str, user: str) -> dict:
    if not enabled():
        raise LLMDisabled("LLM is not configured")
    payload = {
        "model": LLM_MODEL,
        "messages": [
            {"role": "system", "content": system},
            {"role": "user", "content": user},
        ],
        "temperature": 0,
        "max_tokens": LLM_MAX_TOKENS,
    }
    try:
        return _post(payload, with_json_mode=True)
    except LLMError as first:
        # 部分 OpenAI 兼容网关不支持 response_format；去掉后重试一次。
        if "response_format" in str(first).lower() or "400" in str(first):
            return _post(payload, with_json_mode=False)
        raise


def classify_agent_goal(goal: str, months: list[str]) -> dict:
    """只让模型选意图和月份，不让它生成金额或账本结论。"""
    system = """你是家庭财务 Agent 的意图分类器。
只输出 JSON，不要解释，不要输出 Markdown。
JSON 字段：
{"intent":"monthly_review|overspend_reason|saving_plan|subscription_audit|general",
 "month":"YYYY-MM 或 null",
 "focus_category":"分类名或 null",
 "confidence":0到1的小数}
规则：
- 复盘/总结/月报 -> monthly_review
- 超支/为什么/花多/原因 -> overspend_reason
- 省钱/节省/优化/控制 -> saving_plan
- 订阅/续费/VIP/会员 -> subscription_audit
- 其他 -> general
- 用户说上个月就把 month 设为上个月；否则 null。
- 不确定时 intent=general，confidence 低于 0.6。"""
    user = f"可选月份：{', '.join(months)}\n用户原话：{goal}"
    return chat_json(system, user)
