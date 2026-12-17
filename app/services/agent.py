"""有边界的家庭财务 Agent：计划 → 调工具 → 校验 → 人在回路。

没有外部 LLM 也能运行：目标识别和步骤规划是确定性的；所有数字来自账本查询，
写操作仍然只生成建议/跳转，不自动改账、不自动付款。
"""
from __future__ import annotations

import time
from datetime import date, datetime

from . import llm
from . import dashboard as dashboard_service
from .ledger import visible_condition
from .text import month_bounds, month_key, shift_month

INTENT_LABELS = {
    "monthly_review": "本月财务复盘",
    "overspend_reason": "超支原因分析",
    "saving_plan": "省钱建议",
    "subscription_audit": "订阅审计",
    "general": "家庭财务体检",
}


def _money(cents: int | None) -> str:
    return f"¥{(cents or 0) / 100:,.2f}"


def _pct(value: float | None) -> str:
    return "—" if value is None else f"{value:+.1f}%"


def _detect_intent(text: str) -> str:
    value = (text or "").strip().lower()
    if any(word in value for word in ("订阅", "续费", "vip", "自动扣", "会员")):
        return "subscription_audit"
    if any(word in value for word in ("超支", "为什么", "花多", "原因", "怎么花")):
        return "overspend_reason"
    if any(word in value for word in ("省", "节省", "优化", "控制", "少花")):
        return "saving_plan"
    if any(word in value for word in ("复盘", "总结", "月报", "体检", "盘点")):
        return "monthly_review"
    return "general"


def _resolve_month(text: str) -> str:
    current = month_key()
    if "上个月" in text or "上月" in text:
        return shift_month(current, -1)
    if "下个月" in text:
        return shift_month(current, 1)
    return current


def _load_memories(conn, user_id: int, family_id: int) -> list[str]:
    rows = conn.execute(
        """SELECT content FROM agent_memories
           WHERE user_id = ? AND family_id = ? ORDER BY id DESC LIMIT 8""",
        (user_id, family_id),
    ).fetchall()
    return [row["content"] for row in rows]


def _category_delta(conn, family, month: str) -> list[dict]:
    current = dashboard_service.get_dashboard(conn, family=family, month=month)
    previous = dashboard_service.get_dashboard(conn, family=family, month=shift_month(month, -1))
    prev_map = {row["name"]: row["amount_cents"] for row in previous["categories"] if not row.get("private")}
    result = []
    for row in current["categories"]:
        if row.get("private"):
            continue
        before = prev_map.get(row["name"], 0)
        result.append({
            "name": row["name"],
            "amount_cents": row["amount_cents"],
            "prev_cents": before,
            "delta_cents": row["amount_cents"] - before,
            "pct": round((row["amount_cents"] - before) / before * 100, 1) if before else None,
            "share_pct": row["pct"],
        })
    return sorted(result, key=lambda item: item["delta_cents"], reverse=True)


def _merchant_delta(conn, family, month: str, limit: int = 3) -> list[dict]:
    viewer_id = family["user"]["id"]
    family_id = family["family_id"]
    start, end = month_bounds(month)
    prev_start, prev_end = month_bounds(shift_month(month, -1))

    def collect(begin: str, finish: str) -> dict[str, int]:
        rows = conn.execute(
            f"""SELECT COALESCE(NULLIF(TRIM(t.merchant), ''), '未标注商家') AS merchant,
                       SUM(t.amount_cents) AS amount
                FROM transactions t
                WHERE t.family_id = ? AND t.status = 'active' AND t.direction = 'expense'
                  AND t.txn_date >= ? AND t.txn_date <= ? AND {visible_condition(viewer_id)}
                GROUP BY merchant""",
            (family_id, begin, finish),
        ).fetchall()
        return {row["merchant"]: int(row["amount"]) for row in rows}

    current = collect(start, end)
    previous = collect(prev_start, prev_end)
    changes = [
        {
            "merchant": name,
            "amount_cents": amount,
            "prev_cents": previous.get(name, 0),
            "delta_cents": amount - previous.get(name, 0),
        }
        for name, amount in current.items()
    ]
    return sorted(changes, key=lambda item: item["delta_cents"], reverse=True)[:limit]


def _subscriptions(conn, family_id: int) -> list[dict]:
    rows = conn.execute(
        """SELECT * FROM subscriptions
           WHERE family_id = ? AND status IN ('candidate','subscribed')
           ORDER BY amount_cents DESC""",
        (family_id,),
    ).fetchall()
    return [dict(row) for row in rows]


def _pending_reminders(conn, family_id: int) -> list[dict]:
    rows = conn.execute(
        """SELECT id, type, title, body, severity, due_date FROM reminders
           WHERE family_id = ? AND status = 'pending'
           ORDER BY CASE severity WHEN 'high' THEN 0 WHEN 'normal' THEN 1 ELSE 2 END, due_date
           LIMIT 5""",
        (family_id,),
    ).fetchall()
    return [dict(row) for row in rows]


def _verification(conn, family, summary: dict, steps: list[dict]) -> list[str]:
    checks = ["所有金额来自账本确定性聚合，未由模型估算"]
    visible = sum(row["amount_cents"] for row in summary["categories"] if not row.get("private"))
    hidden = summary["totals"]["hidden_private_cents"]
    if abs(visible + hidden - summary["totals"]["expense_cents"]) <= 1:
        checks.append("分类合计与本月支出核对一致")
    else:
        checks.append("分类合计与本月支出存在差异，已标注")
    checks.append("明细已按当前用户可见范围过滤")
    checks.append("本次运行只读，没有修改账目或创建提醒")
    if any("visible" in str(step.get("tool", "")) for step in steps):
        checks.append("已排除伴侣私密账目明细，仅保留匿名汇总")
    return checks


def run_agent(conn, *, family: dict, goal: str) -> dict:
    started = time.perf_counter()
    goal = (goal or "").strip()[:120]
    intent = _detect_intent(goal)
    month = _resolve_month(goal)
    engine = "rules"
    fallback_reason = ""
    llm_focus = None
    if llm.enabled():
        try:
            llm_months = [month, shift_month(month, -1), shift_month(month, 1)]
            parsed = llm.classify_agent_goal(goal, llm_months)
            candidate_intent = str(parsed.get("intent") or "")
            candidate_month = str(parsed.get("month") or "")
            if candidate_intent in INTENT_LABELS:
                intent = candidate_intent
            if candidate_month in llm_months:
                month = candidate_month
            candidate_focus = str(parsed.get("focus_category") or "").strip()
            llm_focus = candidate_focus or None
            engine = "llm"
        except Exception as exc:
            fallback_reason = type(exc).__name__
    summary = dashboard_service.get_dashboard(conn, family=family, month=month)
    steps: list[dict] = []
    memories = _load_memories(conn, family["user"]["id"], family["family_id"])
    focus_names = [row["name"] for row in summary["categories"] if not row.get("private")]

    def call(tool: str, label: str, fn):
        begin = time.perf_counter()
        result = fn()
        steps.append({
            "tool": tool,
            "label": label,
            "status": "done",
            "ms": round((time.perf_counter() - begin) * 1000, 1),
        })
        return result

    if engine == "llm":
        steps.append({"tool": "llm_intent", "label": "理解目标与时间范围", "status": "done", "ms": 0})
    call("ledger_summary", f"读取 {month} 收支与预算", lambda: summary)

    previous = call(
        "ledger_compare", "对比上月支出", lambda: dashboard_service.get_dashboard(
            conn, family=family, month=shift_month(month, -1)
        ),
    )
    category_delta = []
    merchant_delta = []
    subs = []
    reminders = []

    if intent in {"monthly_review", "overspend_reason", "saving_plan"}:
        category_delta = call("category_delta", "计算类目增减", lambda: _category_delta(conn, family, month))
    if intent in {"monthly_review", "overspend_reason", "saving_plan"}:
        merchant_delta = call("merchant_delta", "定位变化最大的商家", lambda: _merchant_delta(conn, family, month))
    if intent in {"monthly_review", "saving_plan", "subscription_audit"}:
        subs = call("subscriptions", "读取订阅候选", lambda: _subscriptions(conn, family["family_id"]))
    if intent in {"monthly_review", "overspend_reason", "general"}:
        reminders = call("reminders", "检查待处理提醒", lambda: _pending_reminders(conn, family["family_id"]))

    total = summary["totals"]
    budget = summary["budget"]
    findings: list[dict] = []

    top_category = next((row for row in summary["categories"] if not row.get("private")), None)
    if top_category:
        findings.append({
            "title": f"{top_category['name']}是最大开销",
            "text": f"{_money(top_category['amount_cents'])}，占可见支出的 {top_category['pct']}%。",
            "tone": "neutral",
        })

    if budget["budget_cents"]:
        if budget["over_cents"]:
            findings.append({
                "title": "本月已经超支",
                "text": f"预算 {_money(budget['budget_cents'])}，已支出 {_money(budget['spent_cents'])}，超出 {_money(budget['over_cents'])}。",
                "tone": "warning",
            })
        else:
            findings.append({
                "title": f"预算已用 {budget['pct']}%",
                "text": f"剩余 {_money(budget['remaining_cents'])}" + (f"，接下来 {budget['days_left']} 天日均可用 {_money(budget['daily_available_cents'])}。" if budget["days_left"] else "。"),
                "tone": "warning" if budget["pct"] >= 80 else "positive",
            })

    if intent in {"overspend_reason", "monthly_review"}:
        increases = [row for row in category_delta if row["delta_cents"] > 0][:2]
        for row in increases:
            findings.append({
                "title": f"{row['name']}较上月增加 {_money(row['delta_cents'])}",
                "text": f"本月 {_money(row['amount_cents'])}，上月 {_money(row['prev_cents'])}，变化 {_pct(row['pct'])}。",
                "tone": "warning",
            })
        if merchant_delta and merchant_delta[0]["delta_cents"] > 0:
            row = merchant_delta[0]
            findings.append({
                "title": f"{row['merchant']} 是最大增量商家",
                "text": f"较上月增加 {_money(row['delta_cents'])}，本月 {_money(row['amount_cents'])}。",
                "tone": "warning",
            })

    if intent == "saving_plan":
        for row in summary["categories"][:3]:
            if row.get("private") or not row["amount_cents"]:
                continue
            findings.append({
                "title": f"{row['name']}压缩 10% 可省 {_money(round(row['amount_cents'] * 0.1))}",
                "text": f"本月该类支出 {_money(row['amount_cents'])}；只是测算，不自动调整任何账目。",
                "tone": "neutral",
            })

    if intent == "subscription_audit" or (subs and intent in {"monthly_review", "saving_plan"}):
        monthly = sum(int(row["amount_cents"]) for row in subs)
        findings.append({
            "title": f"发现 {len(subs)} 个订阅候选",
            "text": f"按月合计 {_money(monthly)}；其中首月/首次扣款 {sum(1 for row in subs if row.get('source') == 'first_charge')} 个。",
            "tone": "warning" if subs else "positive",
        })
        for row in subs[:3]:
            findings.append({
                "title": f"{row['merchant']} · {_money(row['amount_cents'])}/{'月' if row['cadence'] == 'monthly' else '年'}",
                "text": f"状态：{'已确认' if row['status'] == 'subscribed' else '待确认'}；来源：{'首月扣款' if row.get('source') == 'first_charge' else '连续扣款识别'}。请自行确认是否还需要。",
                "tone": "neutral",
            })

    if reminders:
        findings.append({
            "title": f"有 {len(reminders)} 条待处理提醒",
            "text": "、".join(row["title"] for row in reminders[:3]),
            "tone": "warning" if any(row["severity"] == "high" for row in reminders) else "neutral",
        })

    if intent == "monthly_review":
        headline = f"{month} 支出 {_money(total['expense_cents'])}，结余 {_money(total['balance_cents'])}"
        summary_text = (
            f"本月收入 {_money(total['income_cents'])}，支出 {_money(total['expense_cents'])}，"
            f"较上月 {_pct(total['change_pct'])}。"
            + (f"预算使用 {budget['pct']}%。" if budget["budget_cents"] else "")
        )
    elif intent == "overspend_reason":
        headline = f"超支定位：{month} 支出 {_money(total['expense_cents'])}"
        if budget["over_cents"]:
            summary_text = f"本月已超出预算 {_money(budget['over_cents'])}，主要看类目和商家增量。"
        else:
            summary_text = f"本月尚未超出预算；支出较上月 {_pct(total['change_pct'])}，下面是主要变化。"
    elif intent == "saving_plan":
        headline = "可压缩空间来自高频类目和订阅"
        summary_text = (
            f"本月支出 {_money(total['expense_cents'])}。以下只是基于账本的测算，"
            "不构成投资建议，也不会自动改预算。"
        )
    elif intent == "subscription_audit":
        monthly = sum(int(row["amount_cents"]) for row in subs)
        headline = f"订阅审计：{len(subs)} 个候选，按月 {_money(monthly)}"
        summary_text = "重点确认首月扣款和不再使用的会员；应用不会自动取消或代扣。"
    else:
        headline = f"家庭财务体检：本月支出 {_money(total['expense_cents'])}"
        summary_text = (
            f"收入 {_money(total['income_cents'])}，结余 {_money(total['balance_cents'])}。"
            + (f"预算使用 {budget['pct']}%。" if budget["budget_cents"] else "")
        )

    # 长期记忆只影响呈现，不改变事实。
    concise = any("简洁" in item or "简短" in item for item in memories)
    focus = llm_focus if llm_focus in focus_names else next(
        (name for name in focus_names for item in memories if name and name in item), None
    )
    if focus:
        findings.sort(key=lambda item: 0 if focus in item["title"] else 1)
        findings.insert(0, {
            "title": f"按你的长期关注：{focus}",
            "text": "这条偏好来自你的 Agent 记忆，只影响排序，不改变账本数字。",
            "tone": "neutral",
        })
    if concise:
        findings = findings[:3]
    else:
        findings = findings[:7]

    evidence = [
        {"label": "本月支出", "value": _money(total["expense_cents"])},
        {"label": "本月收入", "value": _money(total["income_cents"])},
        {"label": "本月结余", "value": _money(total["balance_cents"])},
        {"label": "较上月", "value": _pct(total["change_pct"])},
    ]
    if budget["budget_cents"]:
        evidence.append({"label": "预算使用", "value": f"{budget['pct']}%"})
    evidence.append({"label": "覆盖账目", "value": f"{total['expense_count']} 笔支出"})

    actions = [
        {"label": "查看本月看板", "href": "#/home"},
        {"label": "查看订阅", "href": "#/reminders"},
        {"label": "翻账单", "href": "#/transactions"},
    ]
    if budget["budget_cents"]:
        actions.insert(0, {"label": "调整预算", "href": "#/settings?tab=budget"})

    return {
        "goal": goal,
        "intent": intent,
        "intent_label": INTENT_LABELS.get(intent, "家庭财务体检"),
        "month": month,
        "headline": headline,
        "summary": summary_text,
        "plan": steps,
        "findings": findings,
        "evidence": evidence,
        "actions": actions,
        "verification": _verification(conn, family, summary, steps),
        "memory_used": memories,
        "memory_focus": focus,
        "scope_note": (
            f"另有 {total['hidden_private_count']} 笔伴侣私密支出，仅计入总额，不展示明细。"
            if total["hidden_private_count"] else "所有可见账目均已纳入分析。"
        ),
        "duration_ms": round((time.perf_counter() - started) * 1000, 1),
        "engine": engine,
        "llm_model": llm.info().get("model") if engine == "llm" else None,
        "fallback_reason": fallback_reason,
        "as_of": datetime.now().astimezone().isoformat(timespec="seconds"),
    }


def add_memory(conn, *, family_id: int, user_id: int, content: str) -> dict:
    content = (content or "").strip()[:120]
    if not content:
        raise ValueError("记忆内容不能为空")
    now = datetime.now().astimezone().isoformat(timespec="seconds")
    memory_id = conn.execute(
        "INSERT INTO agent_memories(family_id, user_id, content, created_at) VALUES (?, ?, ?, ?)",
        (family_id, user_id, content, now),
    ).lastrowid
    return {"id": memory_id, "content": content, "created_at": now}


def list_memories(conn, *, family_id: int, user_id: int) -> list[dict]:
    rows = conn.execute(
        """SELECT id, content, created_at FROM agent_memories
           WHERE family_id = ? AND user_id = ? ORDER BY id DESC LIMIT 20""",
        (family_id, user_id),
    ).fetchall()
    return [dict(row) for row in rows]


def delete_memory(conn, *, family_id: int, user_id: int, memory_id: int) -> None:
    conn.execute(
        "DELETE FROM agent_memories WHERE id = ? AND family_id = ? AND user_id = ?",
        (memory_id, family_id, user_id),
    )
