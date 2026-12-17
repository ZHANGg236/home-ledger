"""一句话查账：意图白名单 + 确定性聚合 + 模板化解读。

刻意不使用 NL2SQL。所有数值来自参数化 SQL；LLM/规则只负责选函数，
换用托管 LLM 时也只会得到 intent 与参数，无法直接写 SQL 或改数。
"""
from __future__ import annotations

import re
import time
from datetime import date, timedelta

from .ledger import visible_condition
from .text import (
    CATEGORY_ALIASES,
    category_name_map,
    month_key,
    normalize_text,
    shift_month,
)

SUGGESTIONS = [
    "这个月我俩外卖一共多少？",
    "这个月谁花得更多？",
    "预算还剩多少？",
    "这个月和上个月比呢？",
    "有哪些自动续费？",
    "信用卡什么时候还？",
]


def _period_bounds(text: str) -> tuple[str, str, str]:
    """返回 (start_date, end_exclusive, 展示标签)。"""
    today = date.today()
    year, month = today.year, today.month
    current_start = date(year, month, 1)
    next_start = date(year + (month // 12), month % 12 + 1, 1)

    if "上个月" in text or "上月" in text:
        key = shift_month(month_key(today), -1)
        y, m = map(int, key.split("-"))
        start = date(y, m, 1)
        end = date(y + (m // 12), m % 12 + 1, 1)
        return start.isoformat(), end.isoformat(), f"{m}月"
    if "近三个月" in text or "最近三个月" in text or "近3个月" in text or "最近3个月" in text:
        start = date(year, month, 1)
        for _ in range(2):
            key = shift_month(f"{start.year:04d}-{start.month:02d}", -1)
            y, m = map(int, key.split("-"))
            start = date(y, m, 1)
        return start.isoformat(), next_start.isoformat(), "近3个月"
    if "近六个月" in text or "最近六个月" in text or "近6个月" in text or "最近6个月" in text:
        start = date(year, month, 1)
        for _ in range(5):
            key = shift_month(f"{start.year:04d}-{start.month:02d}", -1)
            y, m = map(int, key.split("-"))
            start = date(y, m, 1)
        return start.isoformat(), next_start.isoformat(), "近6个月"
    if "今年" in text or "本年" in text:
        return date(year, 1, 1).isoformat(), next_start.isoformat(), f"{year}年"
    if "上个星期" in text or "上周" in text:
        monday = today - timedelta(days=today.weekday() + 7)
        return monday.isoformat(), (monday + timedelta(days=7)).isoformat(), "上周"
    if "这个星期" in text or "本周" in text:
        monday = today - timedelta(days=today.weekday())
        return monday.isoformat(), (monday + timedelta(days=7)).isoformat(), "本周"
    match = re.search(r"(20\d{2})年(\d{1,2})月", text)
    if match:
        y, m = int(match.group(1)), int(match.group(2))
        end = date(y + (m // 12), m % 12 + 1, 1)
        return date(y, m, 1).isoformat(), end.isoformat(), f"{y}年{m}月"
    match = re.search(r"(?<![\d])(\d{1,2})月", text)
    if match:
        m = int(match.group(1))
        if 1 <= m <= 12:
            end = date(year + (m // 12), m % 12 + 1, 1)
            return date(year, m, 1).isoformat(), end.isoformat(), f"{m}月"
    return current_start.isoformat(), next_start.isoformat(), f"{month}月"


def _category_in_text(text: str) -> tuple[int | None, str | None]:
    haystack = normalize_text(text)
    best: tuple[int | None, str | None, int] = (None, None, 0)
    for alias, code in CATEGORY_ALIASES.items():
        key = normalize_text(alias)
        if key and key in haystack and len(key) > best[2]:
            best = (None, code, len(key))
    if best[1] is None:
        return None, None
    return None, best[1]


def _merchant_in_text(conn, text: str) -> str | None:
    haystack = normalize_text(text)
    rows = conn.execute(
        "SELECT DISTINCT merchant FROM transactions WHERE status = 'active' AND length(merchant) >= 2 LIMIT 500"
    ).fetchall()
    best = None
    for row in rows:
        name = row["merchant"]
        key = normalize_text(name)
        if key and key in haystack and (best is None or len(key) > len(normalize_text(best))):
            best = name
    if best:
        return best
    match = re.search(r"在([\u4e00-\u9fa5A-Za-z0-9·]{2,12})(?:花|消费|买|吃|用)", text)
    return match.group(1) if match else None


def _visible_sum(conn, family_id: int, start: str, end: str, viewer_id: int, direction: str = "expense", owner_id: int | None = None) -> dict:
    if owner_id:
        where = "t.family_id = ? AND t.status = 'active' AND t.direction = ? AND t.txn_date >= ? AND t.txn_date < ? AND t.owner_user_id = ?"
        params = [family_id, direction, start, end, owner_id]
    else:
        where = f"t.family_id = ? AND t.status = 'active' AND t.direction = ? AND t.txn_date >= ? AND t.txn_date < ? AND {visible_condition(viewer_id)}"
        params = [family_id, direction, start, end]
    row = conn.execute(
        f"SELECT COALESCE(SUM(t.amount_cents),0) AS amount, COUNT(*) AS cnt FROM transactions t WHERE {where}",
        params,
    ).fetchone()
    return {"amount": int(row["amount"]), "count": int(row["cnt"])}


def _hidden_sum(conn, family_id: int, start: str, end: str, viewer_id: int) -> dict:
    row = conn.execute(
        """SELECT COALESCE(SUM(t.amount_cents),0) AS amount, COUNT(*) AS cnt FROM transactions t
           WHERE t.family_id = ? AND t.status = 'active' AND t.direction = 'expense'
             AND t.txn_date >= ? AND t.txn_date < ? AND t.owner_user_id != ? AND t.visible_to_partner = 0""",
        (family_id, start, end, viewer_id),
    ).fetchone()
    return {"amount": int(row["amount"]), "count": int(row["cnt"])}


def _all_sum(conn, family_id: int, start: str, end: str, direction: str = "expense") -> dict:
    row = conn.execute(
        """SELECT COALESCE(SUM(amount_cents),0) AS amount, COUNT(*) AS cnt FROM transactions
           WHERE family_id = ? AND status = 'active' AND direction = ? AND txn_date >= ? AND txn_date < ?""",
        (family_id, direction, start, end),
    ).fetchone()
    return {"amount": int(row["amount"]), "count": int(row["cnt"])}


def _hidden_note(hidden: dict, partner_name: str, included: bool = False) -> str:
    if not hidden["amount"]:
        return ""
    if included:
        return f"其中包含 {partner_name} 的 {hidden['count']} 笔私密支出（合计 ¥{hidden['amount'] / 100:,.2f}），按隐私规则不展示商家与明细。"
    return f"另有 {partner_name} 的 {hidden['count']} 笔私密支出（合计 ¥{hidden['amount'] / 100:,.2f}），未计入本次分类明细。"


def _txn_rows(conn, family_id: int, start: str, end: str, viewer_id: int, *, category_code: str | None = None, merchant: str | None = None, direction: str = "expense", owner_id: int | None = None, limit: int = 6) -> list[dict]:
    where = [
        "t.family_id = ?", "t.status = 'active'", "t.direction = ?",
        "t.txn_date >= ?", "t.txn_date < ?", visible_condition(viewer_id),
    ]
    params: list = [family_id, direction, start, end]
    if category_code:
        where.append("c.code = ?")
        params.append(category_code)
    if merchant:
        where.append("t.merchant LIKE ?")
        params.append(f"%{merchant}%")
    if owner_id:
        where.append("t.owner_user_id = ?")
        params.append(owner_id)
    rows = conn.execute(
        f"""SELECT t.id, t.txn_date, t.txn_time, t.amount_cents, t.merchant, t.item,
                   c.name AS category_name, c.icon AS category_icon, u.name AS owner_name, u.avatar_color
            FROM transactions t LEFT JOIN categories c ON c.id = t.category_id
            JOIN users u ON u.id = t.owner_user_id
            WHERE {' AND '.join(where)}
            ORDER BY t.txn_date DESC, t.id DESC LIMIT ?""",
        [*params, limit],
    ).fetchall()
    return [
        {
            "id": row["id"],
            "date": row["txn_date"],
            "time": row["txn_time"],
            "amount_cents": row["amount_cents"],
            "merchant": row["merchant"],
            "item": row["item"],
            "category_name": row["category_name"],
            "category_icon": row["category_icon"],
            "owner_name": row["owner_name"],
            "owner_color": row["avatar_color"],
        }
        for row in rows
    ]


def _base(intent: str, label: str, period_label: str, start: str, end: str) -> dict:
    return {
        "intent": intent,
        "label": label,
        "period": {"start": start, "end": end, "label": period_label},
        "headline": "—",
        "sentence": "",
        "scope_note": "",
        "breakdown": [],
        "transactions": [],
        "suggestions": SUGGESTIONS,
        "amount_cents": None,
        "has_result": False,
    }


def answer_question(conn, *, family: dict, text: str) -> dict:
    family_id = family["family_id"]
    viewer_id = family["user"]["id"]
    partner = family.get("partner") or {}
    partner_name = partner.get("name", "伴侣")
    raw = (text or "").strip()[:100]
    norm = normalize_text(raw)

    compare_words = ("比上个月", "比上月", "和上个月比", "跟上月比", "较上月", "环比", "对比上月", "和上月比", "比这个月")
    is_compare = any(word in norm for word in compare_words)
    if is_compare:
        # 比较类问题默认以「这个月」为当期；只有用户明确以「上个月」开头时才反过来。
        current_key = month_key()
        y, m = map(int, current_key.split("-"))
        if raw.startswith(("上个月", "上月")):
            prev_key = shift_month(current_key, -1)
            py, pm = map(int, prev_key.split("-"))
            start = date(py, pm, 1).isoformat()
            end = date(py + (pm // 12), pm % 12 + 1, 1).isoformat()
            period_label = f"{pm}月"
        else:
            start = date(y, m, 1).isoformat()
            end = date(y + (m // 12), m % 12 + 1, 1).isoformat()
            period_label = f"{m}月"
    else:
        start, end, period_label = _period_bounds(raw)

    if not norm:
        result = _base("help", "可以这样问", period_label, start, end)
        result.update({
            "headline": "问我家里的钱",
            "sentence": "试试问「这个月外卖花了多少」「预算还剩多少」「谁花得更多」。",
            "suggestions": SUGGESTIONS,
        })
        return result

    # 1) 还款
    if any(word in norm for word in ("还款", "还信用卡", "花呗几号", "到期", "账单日", "什么时候还", "几号还", "信用卡", "花呗")):
        result = _base("repayment", "还款日历", period_label, start, end)
        cards = conn.execute(
            "SELECT * FROM accounts WHERE family_id = ? AND repayment_day IS NOT NULL ORDER BY repayment_day",
            (family_id,),
        ).fetchall()
        today = date.today()
        rows = []
        for card in cards:
            day_no = int(card["repayment_day"])
            year, month = today.year, today.month
            if day_no < today.day:
                key = shift_month(month_key(today), 1)
                year, month = map(int, key.split("-"))
            import calendar

            due = date(year, month, min(day_no, calendar.monthrange(year, month)[1]))
            rows.append({
                "label": card["alias"],
                "value": f"{due.month}月{due.day}日",
                "amount_cents": card["bill_cents"],
                "meta": f"{card['tail_no'] or '—'} · 约 ¥{card['bill_cents'] / 100:,.2f}",
            })
        result["breakdown"] = rows
        if rows:
            nearest = min(rows, key=lambda item: item["value"])
            result["headline"] = nearest["value"]
            result["sentence"] = f"最近一笔是{nearest['label']}，{nearest['meta']}。本版本只提醒，不代还款。"
            result["has_result"] = True
            result["amount_cents"] = nearest["amount_cents"]
        else:
            result["headline"] = "还没有录入信用卡"
            result["sentence"] = "在「设置 → 负债账户」录入卡名和还款日，我就能提前 3 天提醒你。"
        return result

    # 2) 订阅
    if any(word in norm for word in ("订阅", "续费", "会员", "自动扣", "自动续")):
        result = _base("subscription", "订阅侦查", period_label, start, end)
        rows = conn.execute(
            "SELECT * FROM subscriptions WHERE family_id = ? AND status IN ('candidate','subscribed') ORDER BY amount_cents DESC",
            (family_id,),
        ).fetchall()
        result["breakdown"] = [
            {
                "label": row["merchant"],
                "value": f"¥{row['amount_cents'] / 100:,.2f}",
                "amount_cents": row["amount_cents"],
                "meta": {"monthly": "每月", "yearly": "每年"}.get(row["cadence"], "周期扣费") + (" · 待确认" if row["status"] == "candidate" else " · 监控中"),
            }
            for row in rows
        ]
        total = sum(row["amount_cents"] for row in rows if row["cadence"] == "monthly")
        if rows:
            result["headline"] = f"{len(rows)} 个"
            result["sentence"] = f"发现 {len(rows)} 个疑似自动续费，按当前扣款合计约 ¥{total / 100:,.0f}/月。你可以逐个确认或忽略。"
            result["has_result"] = True
            result["amount_cents"] = total
        else:
            result["headline"] = "没发现"
            result["sentence"] = "近几个月没有识别到明显的周期扣费。"
        return result

    # 3) 预算
    if any(word in norm for word in ("预算", "还能花", "可用额度", "超支")):
        result = _base("budget", "预算剩余", period_label, start, end)
        month = start[:7]
        total = conn.execute(
            "SELECT amount_cents FROM budgets WHERE family_id = ? AND month = ? AND category_id = 0",
            (family_id, month),
        ).fetchone()
        if not total:
            result["headline"] = "未设置"
            result["sentence"] = "本月还没有家庭预算。去「设置 → 预算」定一个额度，我会在 80% 和超支时提醒你。"
            return result
        spent = _all_sum(conn, family_id, start, end, "expense")
        remaining = total["amount_cents"] - spent["amount"]
        pct = round(spent["amount"] / total["amount_cents"] * 100) if total["amount_cents"] else 0
        hidden = _hidden_sum(conn, family_id, start, end, viewer_id)
        result["headline"] = f"¥{max(remaining, 0) / 100:,.0f}"
        if remaining >= 0:
            result["sentence"] = f"本月预算 ¥{total['amount_cents'] / 100:,.0f}，已用 ¥{spent['amount'] / 100:,.0f}（{pct}%），还剩 ¥{remaining / 100:,.0f}。"
        else:
            result["sentence"] = f"本月预算已超出 ¥{abs(remaining) / 100:,.0f}（已用 {pct}%），建议调整预算或减少非必要支出。"
        cat_rows = conn.execute(
            """SELECT b.amount_cents, c.name, c.icon, c.color,
                      (SELECT COALESCE(SUM(t.amount_cents),0) FROM transactions t
                       WHERE t.family_id = b.family_id AND t.category_id = b.category_id
                         AND t.status = 'active' AND t.direction = 'expense'
                         AND substr(t.txn_date,1,7) = b.month) AS spent
               FROM budgets b JOIN categories c ON c.id = b.category_id
               WHERE b.family_id = ? AND b.month = ? AND b.category_id != 0
               ORDER BY spent * 1.0 / b.amount_cents DESC LIMIT 5""",
            (family_id, month),
        ).fetchall()
        result["breakdown"] = [
            {
                "label": f"{row['icon']} {row['name']}",
                "value": f"{round(row['spent'] / row['amount_cents'] * 100) if row['amount_cents'] else 0}%",
                "amount_cents": int(row["spent"]),
                "meta": f"¥{row['spent'] / 100:,.0f} / ¥{row['amount_cents'] / 100:,.0f}",
            }
            for row in cat_rows
        ]
        result["scope_note"] = _hidden_note(hidden, partner_name, included=True)
        result["amount_cents"] = remaining
        result["has_result"] = True
        return result

    # 4) 成员对比
    if any(word in norm for word in ("谁花", "谁更", "对比", "比较", "两个人", "两人", "多花", "少花")):
        result = _base("member_compare", "双人对比", period_label, start, end)
        members = []
        for member in family["members"]:
            total = _all_sum_owner(conn, family_id, start, end, member["id"])
            members.append({
                "label": member["name"] + ("（我）" if member["id"] == viewer_id else ""),
                "value": f"¥{total / 100:,.0f}",
                "amount_cents": total,
                "meta": f"{member['role'] == 'owner' and '管账人' or '家庭成员'}",
            })
        members.sort(key=lambda item: item["amount_cents"], reverse=True)
        hidden = _hidden_sum(conn, family_id, start, end, viewer_id)
        result["breakdown"] = members
        if len(members) >= 2 and members[0]["amount_cents"]:
            gap = members[0]["amount_cents"] - members[1]["amount_cents"]
            result["headline"] = members[0]["label"].replace("（我）", "")
            result["sentence"] = f"{period_label}{members[0]['label']}支出最多，共 ¥{members[0]['amount_cents'] / 100:,.0f}，比{members[1]['label']}多 ¥{gap / 100:,.0f}。"
            result["has_result"] = True
            result["amount_cents"] = gap
        else:
            result["headline"] = "暂无数据"
            result["sentence"] = f"{period_label}还没有可比的账目。"
        result["scope_note"] = _hidden_note(hidden, partner_name, included=True)
        return result

    # 5) 类目排行
    if any(word in norm for word in ("排行", "最多", "排名", "哪类", "什么花", "花在哪", "大头")):
        result = _base("category_rank", "支出排行", period_label, start, end)
        rows = conn.execute(
            f"""SELECT c.name, c.icon, c.color, SUM(t.amount_cents) AS amount, COUNT(*) AS cnt
                FROM transactions t JOIN categories c ON c.id = t.category_id
                WHERE t.family_id = ? AND t.status = 'active' AND t.direction = 'expense'
                  AND t.txn_date >= ? AND t.txn_date < ? AND {visible_condition(viewer_id)}
                GROUP BY c.id ORDER BY amount DESC LIMIT 6""",
            (family_id, start, end),
        ).fetchall()
        visible_total = _visible_sum(conn, family_id, start, end, viewer_id)
        result["breakdown"] = [
            {
                "label": f"{row['icon']} {row['name']}",
                "value": f"¥{row['amount'] / 100:,.0f}",
                "amount_cents": int(row["amount"]),
                "meta": f"{round(row['amount'] / visible_total['amount'] * 100) if visible_total['amount'] else 0}% · {row['cnt']} 笔",
            }
            for row in rows
        ]
        if rows:
            top = rows[0]
            pct = round(top["amount"] / visible_total["amount"] * 100) if visible_total["amount"] else 0
            result["headline"] = top["name"]
            result["sentence"] = f"{period_label}支出最多的是{top['name']}，共 ¥{top['amount'] / 100:,.0f}，占 {pct}%。"
            hidden = _hidden_sum(conn, family_id, start, end, viewer_id)
            result["scope_note"] = _hidden_note(hidden, partner_name)
            result["amount_cents"] = int(top["amount"])
            result["has_result"] = True
        else:
            result["headline"] = "暂无支出"
            result["sentence"] = f"{period_label}还没有记录支出。"
        return result

    # 6) 环比
    if is_compare:
        result = _base("period_compare", "月度对比", period_label, start, end)
        prev_start, prev_end, prev_label = _period_bounds("上个月")
        cur = _all_sum(conn, family_id, start, end, "expense")
        prev = _all_sum(conn, family_id, prev_start, prev_end, "expense")
        diff = cur["amount"] - prev["amount"]
        pct = round(diff / prev["amount"] * 100, 1) if prev["amount"] else None
        direction = "多" if diff >= 0 else "少"
        result["headline"] = f"{'+' if diff >= 0 else '−'}¥{abs(diff) / 100:,.0f}"
        result["sentence"] = (
            f"{period_label}支出 ¥{cur['amount'] / 100:,.0f}，比{prev_label} {direction} ¥{abs(diff) / 100:,.0f}"
            + (f"（{'+' if diff >= 0 else ''}{pct}%）。" if pct is not None else "。")
        )
        result["breakdown"] = [
            {"label": prev_label, "value": f"¥{prev['amount'] / 100:,.0f}", "amount_cents": prev["amount"], "meta": "上期"},
            {"label": period_label, "value": f"¥{cur['amount'] / 100:,.0f}", "amount_cents": cur["amount"], "meta": "本期"},
        ]
        result["amount_cents"] = diff
        result["has_result"] = True
        hidden = _hidden_sum(conn, family_id, start, end, viewer_id)
        result["scope_note"] = _hidden_note(hidden, partner_name, included=True)
        return result

    # 7) 商家 / 类目金额
    merchant = _merchant_in_text(conn, raw)
    _, category_code = _category_in_text(raw)
    asks_amount = any(word in norm for word in ("多少", "花了", "支出", "用了", "消费", "一共", "总计", "合计", "查"))
    if merchant or (category_code and (asks_amount or len(norm) <= 20)):
        if merchant:
            result = _base("merchant_amount", f"{merchant}消费", period_label, start, end)
            like = f"%{merchant}%"
            row = conn.execute(
                f"""SELECT COALESCE(SUM(t.amount_cents),0) AS amount, COUNT(*) AS cnt FROM transactions t
                    WHERE t.family_id = ? AND t.status = 'active' AND t.direction = 'expense'
                      AND t.txn_date >= ? AND t.txn_date < ? AND t.merchant LIKE ? AND {visible_condition(viewer_id)}""",
                (family_id, start, end, like),
            ).fetchone()
            amount, cnt = int(row["amount"]), int(row["cnt"])
            result["headline"] = f"¥{amount / 100:,.2f}"
            result["sentence"] = f"{period_label}在「{merchant}」共消费 {cnt} 笔，合计 ¥{amount / 100:,.2f}。"
            result["transactions"] = _txn_rows(conn, family_id, start, end, viewer_id, merchant=merchant)
            result["amount_cents"] = amount
            result["has_result"] = cnt > 0
        else:
            cat_row = conn.execute("SELECT id, name, icon FROM categories WHERE code = ?", (category_code,)).fetchone()
            cat_name = cat_row["name"] if cat_row else category_code
            result = _base("category_amount", f"{cat_name}支出", period_label, start, end)
            row = conn.execute(
                f"""SELECT COALESCE(SUM(t.amount_cents),0) AS amount, COUNT(*) AS cnt FROM transactions t
                    JOIN categories c ON c.id = t.category_id
                    WHERE t.family_id = ? AND t.status = 'active' AND t.direction = 'expense'
                      AND t.txn_date >= ? AND t.txn_date < ? AND c.code = ? AND {visible_condition(viewer_id)}""",
                (family_id, start, end, category_code),
            ).fetchone()
            amount, cnt = int(row["amount"]), int(row["cnt"])
            total = _visible_sum(conn, family_id, start, end, viewer_id)
            pct = round(amount / total["amount"] * 100, 1) if total["amount"] else 0
            result["headline"] = f"¥{amount / 100:,.2f}"
            result["sentence"] = f"{period_label}{cat_name}共 {cnt} 笔，合计 ¥{amount / 100:,.2f}，占可见支出的 {pct}%。"
            result["transactions"] = _txn_rows(conn, family_id, start, end, viewer_id, category_code=category_code)
            result["amount_cents"] = amount
            result["has_result"] = cnt > 0
        hidden = _hidden_sum(conn, family_id, start, end, viewer_id)
        result["scope_note"] = _hidden_note(hidden, partner_name)
        return result

    # 8) 收入 / 结余
    if any(word in norm for word in ("收入", "赚了", "进账", "结余", "存下")):
        result = _base("income", "收入与结余", period_label, start, end)
        income = _all_sum(conn, family_id, start, end, "income")
        expense = _all_sum(conn, family_id, start, end, "expense")
        balance = income["amount"] - expense["amount"]
        result["headline"] = f"¥{income['amount'] / 100:,.0f}"
        result["sentence"] = f"{period_label}收入 ¥{income['amount'] / 100:,.0f}，支出 ¥{expense['amount'] / 100:,.0f}，结余 ¥{balance / 100:,.0f}。"
        result["breakdown"] = [
            {"label": "收入", "value": f"¥{income['amount'] / 100:,.0f}", "amount_cents": income["amount"], "meta": f"{income['cnt']} 笔"},
            {"label": "支出", "value": f"¥{expense['amount'] / 100:,.0f}", "amount_cents": expense["amount"], "meta": f"{expense['cnt']} 笔"},
            {"label": "结余", "value": f"¥{balance / 100:,.0f}", "amount_cents": balance, "meta": "收入 − 支出"},
        ]
        result["amount_cents"] = income["amount"]
        result["has_result"] = True
        hidden = _hidden_sum(conn, family_id, start, end, viewer_id)
        result["scope_note"] = _hidden_note(hidden, partner_name, included=True)
        return result

    # 9) 总支出 / 默认
    result = _base("total_expense", "家庭支出", period_label, start, end)
    expense = _all_sum(conn, family_id, start, end, "expense")
    income = _all_sum(conn, family_id, start, end, "income")
    hidden = _hidden_sum(conn, family_id, start, end, viewer_id)
    result["headline"] = f"¥{expense['amount'] / 100:,.2f}"
    result["sentence"] = f"{period_label}全家共支出 ¥{expense['amount'] / 100:,.2f}，收入 ¥{income['amount'] / 100:,.2f}，结余 ¥{(income['amount'] - expense['amount']) / 100:,.2f}。"
    cat_rows = conn.execute(
        f"""SELECT c.name, c.icon, SUM(t.amount_cents) AS amount FROM transactions t
            JOIN categories c ON c.id = t.category_id
            WHERE t.family_id = ? AND t.status = 'active' AND t.direction = 'expense'
              AND t.txn_date >= ? AND t.txn_date < ? AND {visible_condition(viewer_id)}
            GROUP BY c.id ORDER BY amount DESC LIMIT 4""",
        (family_id, start, end),
    ).fetchall()
    result["breakdown"] = [
        {"label": f"{row['icon']} {row['name']}", "value": f"¥{row['amount'] / 100:,.0f}", "amount_cents": int(row["amount"]), "meta": ""}
        for row in cat_rows
    ]
    result["transactions"] = _txn_rows(conn, family_id, start, end, viewer_id, limit=5)
    result["scope_note"] = _hidden_note(hidden, partner_name, included=True)
    result["amount_cents"] = expense["amount"]
    result["has_result"] = expense["count"] > 0
    if not expense["count"]:
        result["sentence"] = f"{period_label}还没有记录支出，先导入一份账单吧。"
    return result


def _all_sum_owner(conn, family_id: int, start: str, end: str, owner_id: int) -> int:
    row = conn.execute(
        """SELECT COALESCE(SUM(amount_cents),0) AS amount FROM transactions
           WHERE family_id = ? AND status = 'active' AND direction = 'expense'
             AND txn_date >= ? AND txn_date < ? AND owner_user_id = ?""",
        (family_id, start, end, owner_id),
    ).fetchone()
    return int(row["amount"])


def log_query(conn, *, user_id: int, family_id: int, text: str, result: dict, latency_ms: int) -> None:
    from .text import mask_text

    conn.execute(
        """INSERT INTO query_logs(user_id, family_id, text_masked, intent, has_result, latency_ms, created_at)
           VALUES (?, ?, ?, ?, ?, ?, datetime('now'))""",
        (user_id, family_id, mask_text(text), result.get("intent"), int(bool(result.get("has_result"))), latency_ms),
    )
