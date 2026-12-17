"""看板聚合。总额可以包含伴侣私密账目，但明细、商家与私密分类绝不下发。"""
from __future__ import annotations

from datetime import date

from .ledger import visible_condition
from .text import month_bounds, month_key, shift_month


def _sum(conn, family_id: int, month: str, direction: str, visible_for: int | None = None, owner_id: int | None = None) -> dict:
    where = ["t.family_id = ?", "t.status = 'active'", "t.direction = ?", "substr(t.txn_date, 1, 7) = ?"]
    params: list = [family_id, direction, month]
    if visible_for is not None:
        where.append(visible_condition(visible_for))
    if owner_id is not None:
        where.append("t.owner_user_id = ?")
        params.append(owner_id)
    row = conn.execute(
        f"SELECT COALESCE(SUM(t.amount_cents), 0) AS amount, COUNT(*) AS cnt FROM transactions t WHERE {' AND '.join(where)}",
        params,
    ).fetchone()
    return {"amount": int(row["amount"]), "count": int(row["cnt"])}


def get_dashboard(conn, *, family: dict, month: str | None = None) -> dict:
    family_id = family["family_id"]
    viewer_id = family["user"]["id"]
    month = month or month_key()
    try:
        datetime_start, datetime_end = month_bounds(month)
    except Exception:
        month = month_key()
        datetime_start, datetime_end = month_bounds(month)

    current_expense = _sum(conn, family_id, month, "expense")
    current_income = _sum(conn, family_id, month, "income")
    prev_month = shift_month(month, -1)
    prev_expense = _sum(conn, family_id, prev_month, "expense")
    change_pct = None
    if prev_expense["amount"]:
        change_pct = round((current_expense["amount"] - prev_expense["amount"]) / prev_expense["amount"] * 100, 1)

    hidden = conn.execute(
        f"""SELECT COALESCE(SUM(t.amount_cents), 0) AS amount, COUNT(*) AS cnt
            FROM transactions t
            WHERE t.family_id = ? AND t.status = 'active' AND t.direction = 'expense'
              AND substr(t.txn_date, 1, 7) = ?
              AND t.owner_user_id != ? AND t.visible_to_partner = 0""",
        (family_id, month, viewer_id),
    ).fetchone()

    # 分类聚合：只统计当前用户可见的明细；伴侣私密仅作为一个匿名分组合计。
    cats = conn.execute(
        f"""SELECT c.id, c.name, c.icon, c.color, COALESCE(SUM(t.amount_cents), 0) AS amount, COUNT(t.id) AS cnt
            FROM transactions t JOIN categories c ON c.id = t.category_id
            WHERE t.family_id = ? AND t.status = 'active' AND t.direction = 'expense'
              AND substr(t.txn_date, 1, 7) = ? AND {visible_condition(viewer_id)}
            GROUP BY c.id ORDER BY amount DESC""",
        (family_id, month),
    ).fetchall()
    categories = [
        {
            "id": row["id"], "name": row["name"], "icon": row["icon"], "color": row["color"],
            "amount_cents": int(row["amount"]), "count": int(row["cnt"]),
            "pct": round(row["amount"] / current_expense["amount"] * 100, 1) if current_expense["amount"] else 0,
        }
        for row in cats
    ]
    if hidden["amount"]:
        categories.append({
            "id": -1,
            "name": "伴侣私密",
            "icon": "🔒",
            "color": "#B9B3A7",
            "amount_cents": int(hidden["amount"]),
            "count": int(hidden["cnt"]),
            "pct": round(hidden["amount"] / current_expense["amount"] * 100, 1) if current_expense["amount"] else 0,
            "private": True,
        })

    members = []
    for member in family["members"]:
        # 当前查看者能看到的该成员明细（伴侣私密不计入）
        visible_exp = _sum(conn, family_id, month, "expense", visible_for=viewer_id, owner_id=member["id"])
        inc = conn.execute(
            """SELECT COALESCE(SUM(amount_cents), 0) AS amount FROM transactions
               WHERE family_id = ? AND owner_user_id = ? AND direction = 'income'
                 AND status = 'active' AND substr(txn_date, 1, 7) = ?""",
            (family_id, member["id"], month),
        ).fetchone()["amount"]
        hidden_for_viewer = conn.execute(
            """SELECT COALESCE(SUM(amount_cents), 0) AS amount, COUNT(*) AS cnt FROM transactions
               WHERE family_id = ? AND owner_user_id = ? AND direction = 'expense'
                 AND status = 'active' AND substr(txn_date, 1, 7) = ? AND visible_to_partner = 0""",
            (family_id, member["id"], month),
        ).fetchone()
        # 成员总支出是家庭汇总口径，包含伴侣私密，但只返回聚合值，不返回明细。
        full_exp = conn.execute(
            """SELECT COALESCE(SUM(amount_cents), 0) AS amount FROM transactions
               WHERE family_id = ? AND owner_user_id = ? AND direction = 'expense'
                 AND status = 'active' AND substr(txn_date, 1, 7) = ?""",
            (family_id, member["id"], month),
        ).fetchone()["amount"]
        members.append({
            "id": member["id"],
            "name": member["name"],
            "color": member["avatar_color"],
            "role": member["role"],
            "is_me": member["id"] == viewer_id,
            "expense_cents": int(full_exp),
            "visible_expense_cents": int(visible_exp["amount"]),
            "income_cents": int(inc),
            "private_cents": int(hidden_for_viewer["amount"]) if member["id"] != viewer_id else 0,
            "private_count": int(hidden_for_viewer["cnt"]) if member["id"] != viewer_id else 0,
            "pct": round(full_exp / current_expense["amount"] * 100, 1) if current_expense["amount"] else 0,
        })

    # 自己的私密支出金额（可展示给自己）
    own_private = conn.execute(
        """SELECT COALESCE(SUM(amount_cents), 0) AS amount, COUNT(*) AS cnt FROM transactions
           WHERE family_id = ? AND owner_user_id = ? AND visible_to_partner = 0
             AND direction = 'expense' AND status = 'active' AND substr(txn_date, 1, 7) = ?""",
        (family_id, viewer_id, month),
    ).fetchone()
    my_private = {"amount_cents": int(own_private["amount"]), "count": int(own_private["cnt"])}
    for member in members:
        if member["is_me"]:
            member["private_cents"] = my_private["amount_cents"]
            member["private_count"] = my_private["count"]

    budget_rows = conn.execute(
        """SELECT b.*, c.name AS category_name, c.icon, c.color FROM budgets b
           LEFT JOIN categories c ON c.id = b.category_id
           WHERE b.family_id = ? AND b.month = ? ORDER BY b.category_id = 0 DESC, b.amount_cents DESC""",
        (family_id, month),
    ).fetchall()
    total_budget = next((row["amount_cents"] for row in budget_rows if row["category_id"] == 0), 0)
    budget_categories = []
    for row in budget_rows:
        if row["category_id"] == 0:
            continue
        spent = conn.execute(
            f"""SELECT COALESCE(SUM(t.amount_cents), 0) AS amount FROM transactions t
                WHERE t.family_id = ? AND t.direction = 'expense' AND t.status = 'active'
                  AND t.category_id = ? AND substr(t.txn_date, 1, 7) = ?
                  AND {visible_condition(viewer_id)}""",
            (family_id, row["category_id"], month),
        ).fetchone()["amount"]
        pct = round(spent / row["amount_cents"] * 100, 1) if row["amount_cents"] else 0
        budget_categories.append({
            "category_id": row["category_id"],
            "name": row["category_name"],
            "icon": row["icon"],
            "color": row["color"],
            "budget_cents": int(row["amount_cents"]),
            "spent_cents": int(spent),
            "pct": pct,
            "status": "over" if pct >= 100 else "near" if pct >= 80 else "ok",
        })
    spent_total = current_expense["amount"]
    remaining = max(total_budget - spent_total, 0) if total_budget else 0
    days_in_month = (date.fromisoformat(datetime_end) - date.fromisoformat(datetime_start)).days
    today = date.today()
    is_current = month == month_key(today)
    days_left = max(days_in_month - today.day + 1, 0) if is_current else 0
    budget = {
        "budget_cents": total_budget,
        "spent_cents": spent_total,
        "remaining_cents": remaining if total_budget else 0,
        "over_cents": max(spent_total - total_budget, 0) if total_budget else 0,
        "pct": round(spent_total / total_budget * 100, 1) if total_budget else 0,
        "days_left": days_left,
        "daily_available_cents": round(remaining / days_left) if days_left and total_budget else 0,
        "categories": budget_categories,
    }

    trend = []
    for delta in range(-5, 1):
        key = shift_month(month, delta)
        exp = _sum(conn, family_id, key, "expense")["amount"]
        inc = _sum(conn, family_id, key, "income")["amount"]
        year, mon = map(int, key.split("-"))
        trend.append({"month": key, "label": f"{mon}月", "expense_cents": exp, "income_cents": inc})

    recent_rows = conn.execute(
        f"""SELECT t.*, c.name AS category_name, c.icon AS category_icon, c.color AS category_color,
                   c.code AS category_code, u.name AS owner_name, u.avatar_color AS owner_color,
                   a.alias AS account_alias, a.type AS account_type
            FROM transactions t LEFT JOIN categories c ON c.id = t.category_id
            JOIN users u ON u.id = t.owner_user_id LEFT JOIN accounts a ON a.id = t.account_id
            WHERE t.family_id = ? AND t.status = 'active' AND substr(t.txn_date, 1, 7) = ?
              AND {visible_condition(viewer_id)}
            ORDER BY t.txn_date DESC, t.txn_time DESC, t.id DESC LIMIT 7""",
        (family_id, month),
    ).fetchall()
    from .ledger import serialize

    recent = [serialize(row, viewer_id) for row in recent_rows]

    # 可解释的 AI 洞察（确定性计算，文案由模板组织，不产生数字幻觉）
    insights = []
    if categories:
        top = next((c for c in categories if not c.get("private")), categories[0])
        if top["amount_cents"]:
            insights.append({
                "type": "category",
                "title": f"{top['name']}是本月最大开销",
                "text": f"共 ¥{top['amount_cents'] / 100:,.0f}，占家庭支出的 {top['pct']}%。",
                "tone": "neutral",
            })
    if change_pct is not None and prev_expense["amount"]:
        direction = "增加" if change_pct >= 0 else "减少"
        insights.append({
            "type": "compare",
            "title": f"支出较上月{direction} {abs(change_pct)}%",
            "text": f"上月同期 ¥{prev_expense['amount'] / 100:,.0f}，本月 ¥{current_expense['amount'] / 100:,.0f}。",
            "tone": "warning" if change_pct > 15 else "positive" if change_pct < 0 else "neutral",
        })
    if total_budget:
        pct = round(spent_total / total_budget * 100)
        insights.append({
            "type": "budget",
            "title": f"预算已使用 {pct}%",
            "text": (f"剩余 ¥{remaining / 100:,.0f}，接下来 {days_left} 天日均可用 ¥{budget['daily_available_cents'] / 100:,.0f}。" if days_left else "可调整下月预算。"),
            "tone": "warning" if pct >= 80 else "neutral",
        })
    if my_private["count"]:
        insights.append({
            "type": "privacy",
            "title": "你的私密账目已被保护",
            "text": f"本月 {my_private['count']} 笔、共 ¥{my_private['amount_cents'] / 100:,.0f}，不会向伴侣展示商家与明细。",
            "tone": "positive",
        })

    sub_count = conn.execute(
        "SELECT COUNT(*) AS c FROM subscriptions WHERE family_id = ? AND status IN ('candidate','subscribed')",
        (family_id,),
    ).fetchone()["c"]
    reminder_count = conn.execute(
        "SELECT COUNT(*) AS c FROM reminders WHERE family_id = ? AND status = 'pending'", (family_id,)
    ).fetchone()["c"]

    return {
        "month": month,
        "family_name": family["family_name"],
        "viewer": {"id": viewer_id, "name": family["user"]["name"], "role": family["role"]},
        "totals": {
            "expense_cents": current_expense["amount"],
            "income_cents": current_income["amount"],
            "balance_cents": current_income["amount"] - current_expense["amount"],
            "expense_count": current_expense["count"],
            "prev_expense_cents": prev_expense["amount"],
            "change_pct": change_pct,
            "hidden_private_cents": int(hidden["amount"]),
            "hidden_private_count": int(hidden["cnt"]),
            "my_private_cents": my_private["amount_cents"],
        },
        "budget": budget,
        "members": members,
        "categories": categories,
        "trend": trend,
        "recent": recent,
        "insights": insights,
        "counts": {"subscriptions": sub_count, "pending_reminders": reminder_count},
    }
