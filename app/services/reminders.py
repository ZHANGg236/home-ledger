"""提醒服务：还款日、预算阈值、订阅侦查与频控。

MVP 把所有提醒先写入站内提醒中心；接入微信服务号/短信时，
notify worker 只需消费同一条 reminder 记录，不影响业务逻辑。
"""
from __future__ import annotations

import json
from datetime import date, datetime, timedelta, timezone

from .text import clamp_day, month_key, normalize_merchant, shift_month

SUBSCRIPTION_KEYWORDS = ("会员", "vip", "订阅", "连续包月", "包月", "云服务", "云存储", "音乐", "视频", "网盘", "健身", "keep", "爱奇艺", "腾讯", "网易")
FIRST_CHARGE_KEYWORDS = SUBSCRIPTION_KEYWORDS + ("大会员", "盐选", "plus", "连续", "自动续费", "续费", "季卡", "年卡")

# 同一品牌在微信/支付宝/银行账单里的商户名可能不同：统一归并到品牌，渠道不参与判断。
SUBSCRIPTION_BRANDS = {
    "腾讯视频": ("腾讯视频", "腾讯", "qqlive"),
    "爱奇艺": ("爱奇艺", "iqiyi"),
    "优酷": ("优酷", "youku"),
    "芒果TV": ("芒果tv",),
    "哔哩哔哩": ("哔哩哔哩", "bilibili", "大会员"),
    "网易云音乐": ("网易云音乐", "网易云", "netease"),
    "QQ音乐": ("qq音乐", "qqmusic"),
    "酷狗音乐": ("酷狗",),
    "酷我音乐": ("酷我",),
    "喜马拉雅": ("喜马拉雅", "ximalaya"),
    "知乎盐选": ("知乎盐选", "盐选"),
    "得到": ("得到",),
    "百度网盘": ("百度网盘", "百度云"),
    "阿里云盘": ("阿里云盘",),
    "夸克": ("夸克",),
    "萤石云": ("萤石", "ezviz"),
    "微信读书": ("微信读书",),
    "WPS": ("wps", "金山办公"),
    "Office 365": ("office365", "microsoft 365"),
    "京东PLUS": ("京东plus", "京东会员", "plus会员"),
    "淘宝88VIP": ("88vip", "淘宝会员"),
    "美团会员": ("美团会员", "美团外卖会员"),
    "饿了么会员": ("饿了么会员",),
    "Keep": ("keep会员", "keep"),
    "Apple": ("apple", "icloud"),
    "Netflix": ("netflix",),
    "Spotify": ("spotify",),
    "YouTube Premium": ("youtube",),
    "ChatGPT Plus": ("chatgpt", "openai"),
    "Midjourney": ("midjourney",),
    "剪映": ("剪映",),
    "美图": ("美图",),
    "扫描全能王": ("扫描全能王",),
    "讯飞": ("讯飞",),
}


def _subscription_brand(merchant: str) -> str | None:
    normalized = normalize_merchant(merchant)
    for brand, aliases in SUBSCRIPTION_BRANDS.items():
        if any(alias in normalized for alias in aliases):
            return brand
    return None


def _looks_like_membership_store(text: str) -> bool:
    normalized = normalize_merchant(text)
    return any(word in normalized for word in ("会员店", "会员超市", "会员商城", "会员购"))


def now_iso() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _insert(
    conn,
    *,
    family_id: int,
    user_id: int | None,
    type_: str,
    title: str,
    body: str,
    dedup_key: str,
    severity: str = "normal",
    due_date: str | None = None,
    action_url: str = "/reminders",
    meta: dict | None = None,
) -> bool:
    try:
        conn.execute(
            """INSERT INTO reminders(family_id, user_id, type, title, body, severity, status,
                dedup_key, due_date, action_url, meta_json, created_at)
               VALUES (?, ?, ?, ?, ?, ?, 'pending', ?, ?, ?, ?, ?)""",
            (
                family_id, user_id, type_, title, body, severity, dedup_key,
                due_date, action_url, json.dumps(meta or {}, ensure_ascii=False), now_iso(),
            ),
        )
        return True
    except Exception:
        return False


def _budget_spend(conn, family_id: int, month: str, category_id: int) -> int:
    if category_id:
        row = conn.execute(
            """SELECT COALESCE(SUM(amount_cents), 0) AS amount FROM transactions
               WHERE family_id = ? AND direction = 'expense' AND status = 'active'
                 AND category_id = ? AND substr(txn_date, 1, 7) = ?""",
            (family_id, category_id, month),
        ).fetchone()
    else:
        row = conn.execute(
            """SELECT COALESCE(SUM(amount_cents), 0) AS amount FROM transactions
               WHERE family_id = ? AND direction = 'expense' AND status = 'active'
                 AND substr(txn_date, 1, 7) = ?""",
            (family_id, month),
        ).fetchone()
    return int(row["amount"])


def check_budgets(conn, family_id: int, month: str | None = None, user_id: int | None = None) -> int:
    month = month or month_key()
    created = 0
    budgets = conn.execute(
        """SELECT b.*, c.name AS category_name FROM budgets b
           LEFT JOIN categories c ON c.id = b.category_id
           WHERE b.family_id = ? AND b.month = ?""",
        (family_id, month),
    ).fetchall()
    for budget in budgets:
        if budget["amount_cents"] <= 0:
            continue
        spent = _budget_spend(conn, family_id, month, budget["category_id"])
        pct = spent / budget["amount_cents"]
        if pct < 0.8:
            continue
        level = "over" if pct >= 1 else "near"
        threshold = 100 if pct >= 1 else 80
        cat_name = budget["category_name"] or "家庭总预算"
        remaining = budget["amount_cents"] - spent
        if level == "over":
            title = f"{cat_name}预算已超支"
            body = f"已使用 ¥{spent / 100:,.0f}，超出预算 ¥{abs(remaining) / 100:,.0f}。可以在预算页调整额度，或留意后续支出。"
            severity = "high"
        else:
            title = f"{cat_name}预算已用 {round(pct * 100)}%"
            body = f"本月已花 ¥{spent / 100:,.0f}，还剩 ¥{remaining / 100:,.0f}。按当前节奏，月底前可能触顶。"
            severity = "normal" if pct < 0.95 else "high"
        dedup = f"budget:{month}:{budget['category_id']}:{threshold}"
        if _insert(
            conn,
            family_id=family_id,
            user_id=user_id,
            type_="budget",
            title=title,
            body=body,
            dedup_key=dedup,
            severity=severity,
            due_date=date.today().isoformat(),
            action_url="/settings?tab=budget",
            meta={"category_id": budget["category_id"], "pct": round(pct, 3), "spent": spent, "budget": budget["amount_cents"]},
        ):
            created += 1
    return created


def _next_month_day(day: date) -> date:
    key = shift_month(day.strftime("%Y-%m"), 1)
    year, month = map(int, key.split("-"))
    return clamp_day(year, month, day.day)


def detect_first_month_subscriptions(conn, family_id: int, user_id: int | None = None) -> int:
    """首月会员识别：不等第二个月，先提示「可能是自动续费」。

    这是「提醒」而不是「断言」：首月购买 VIP 不一定开通自动续费，因此必须由用户
    确认。只对强信号生效（品牌库或会员/VIP/连续包月等关键词），避免把普通消费
    误报成订阅。
    """
    rows = conn.execute(
        """SELECT id, txn_date, merchant, merchant_norm, item, amount_cents, owner_user_id
           FROM transactions
           WHERE family_id = ? AND direction = 'expense' AND status = 'active'
             AND txn_date >= date('now', '-120 day')
           ORDER BY txn_date ASC, id ASC""",
        (family_id,),
    ).fetchall()
    groups: dict[str, dict] = {}
    for row in rows:
        text = f"{row['merchant']} {row['item']}"
        normalized = normalize_merchant(text)
        if _looks_like_membership_store(text):
            continue
        if any(word in normalized for word in ("退款", "退还", "提现", "还款")):
            continue
        brand = _subscription_brand(row["merchant"]) or _subscription_brand(row["item"])
        keyword_hit = any(keyword in normalized for keyword in FIRST_CHARGE_KEYWORDS)
        if not (brand or keyword_hit):
            continue
        key = brand or normalize_merchant(row["merchant"]) or "unknown"
        group = groups.setdefault(key, {
            "key": key,
            "name": brand or row["merchant"] or row["item"] or "疑似会员",
            "months": set(),
            "rows": [],
        })
        group["months"].add(row["txn_date"][:7])
        group["rows"].append(row)

    created = 0
    today = date.today()
    for group in groups.values():
        if len(group["months"]) != 1:
            # 已经跨月重复的，交给正常的订阅侦查
            continue
        existing = conn.execute(
            "SELECT id, status FROM subscriptions WHERE family_id = ? AND merchant_norm = ? ORDER BY id LIMIT 1",
            (family_id, group["key"]),
        ).fetchone()
        if existing:
            continue
        latest = group["rows"][-1]
        charge_date = date.fromisoformat(latest["txn_date"])
        next_due = _next_month_day(charge_date)
        try:
            sub_id = conn.execute(
                """INSERT INTO subscriptions(family_id, owner_user_id, merchant, merchant_norm,
                    amount_cents, cadence, last_date, status, source, created_at)
                   VALUES (?, ?, ?, ?, ?, 'monthly', ?, 'candidate', 'first_charge', ?)""",
                (
                    family_id, latest["owner_user_id"], group["name"], group["key"],
                    latest["amount_cents"], latest["txn_date"], now_iso(),
                ),
            ).lastrowid
            if next_due >= today:
                title = f"「{group['name']}」可能是自动续费"
                body = (
                    f"{charge_date.month}月{charge_date.day}日有一笔 ¥{latest['amount_cents'] / 100:,.2f} 的会员消费。"
                    f"如果开通了连续包月/自动续费，预计 {next_due.month}月{next_due.day}日 再次扣款。"
                    "可以现在就确认或关闭自动续费，避免第二个月被扣。"
                )
                _insert(
                    conn,
                    family_id=family_id,
                    user_id=user_id or latest["owner_user_id"],
                    type_="subscription",
                    title=title,
                    body=body,
                    dedup_key=f"first_sub:{group['key']}:{latest['id']}",
                    severity="high",
                    due_date=next_due.isoformat(),
                    action_url="/reminders",
                    meta={
                        "subscription_id": sub_id,
                        "next_expected": next_due.isoformat(),
                        "first_txn_id": latest["id"],
                        "source": "first_charge",
                    },
                )
            created += 1
        except Exception:
            pass
    return created


def detect_subscriptions(conn, family_id: int, user_id: int | None = None) -> int:
    """周期扣费 + 订阅类品牌名，生成候选；不替用户取消，也不外传明细。

    判断逻辑刻意与支付渠道无关：微信首月、支付宝续费，只要两边的商户名能归并到
    同一个品牌，仍然会合并成同一个订阅候选，不会因为换了扣款渠道而漏掉。
    """
    rows = conn.execute(
        """SELECT txn_date, merchant, merchant_norm, item, amount_cents, owner_user_id
           FROM transactions
           WHERE family_id = ? AND direction = 'expense' AND status = 'active'
             AND txn_date >= date('now', '-150 day')
           ORDER BY txn_date ASC, id ASC""",
        (family_id,),
    ).fetchall()
    grouped: dict[str, dict] = {}
    for row in rows:
        brand = _subscription_brand(row["merchant"])
        key = brand or normalize_merchant(row["merchant"])
        if not key:
            continue
        group = grouped.setdefault(key, {
            "key": key,
            "name": brand or row["merchant"] or key,
            "months": set(),
            "amounts": [],
            "items": set(),
            "last_date": "",
            "last_amount": 0,
            "owner_user_id": row["owner_user_id"],
            "raw_merchants": set(),
        })
        group["months"].add(row["txn_date"][:7])
        group["amounts"].append(int(row["amount_cents"]))
        group["items"].add(row["item"] or "")
        group["last_date"] = row["txn_date"]
        group["last_amount"] = int(row["amount_cents"])
        group["owner_user_id"] = row["owner_user_id"]
        group["raw_merchants"].add(row["merchant"])

    created = 0
    candidates: list[str] = []
    for group in grouped.values():
        month_cnt = len(group["months"])
        if month_cnt < 2:
            continue
        normalized_name = normalize_merchant(group["name"])
        if _looks_like_membership_store(group["name"]):
            continue
        item_text = " ".join(group["items"])
        is_subscription_name = _subscription_brand(group["name"]) is not None or any(
            keyword in normalized_name for keyword in SUBSCRIPTION_KEYWORDS
        ) or any(keyword in normalize_merchant(item_text) for keyword in SUBSCRIPTION_KEYWORDS)
        # 只靠「每月都有小额支出」很容易把加油、地铁、外卖误判为订阅，
        # 因此金额周期目前只作为辅助证据，不单独触发；必须有订阅品牌/名称关键词。
        if not is_subscription_name:
            continue
        candidates.append(group["name"])
        existing_rows = conn.execute(
            "SELECT id FROM subscriptions WHERE family_id = ? AND merchant_norm = ? ORDER BY id",
            (family_id, group["key"]),
        ).fetchall()
        try:
            if existing_rows:
                keep_id = existing_rows[0]["id"]
                for extra in existing_rows[1:]:
                    conn.execute("DELETE FROM subscriptions WHERE id = ?", (extra["id"],))
                conn.execute(
                    """UPDATE subscriptions SET merchant = ?, amount_cents = ?, last_date = ?, source = 'detected'
                       WHERE id = ?""",
                    (group["name"], group["last_amount"], group["last_date"], keep_id),
                )
            else:
                conn.execute(
                    """INSERT INTO subscriptions(family_id, owner_user_id, merchant, merchant_norm,
                        amount_cents, cadence, last_date, status, source, created_at)
                       VALUES (?, ?, ?, ?, ?, 'monthly', ?, 'candidate', 'detected', ?)""",
                    (
                        family_id, group["owner_user_id"], group["name"], group["key"],
                        group["last_amount"], group["last_date"], now_iso(),
                    ),
                )
            created += 1
        except Exception:
            pass
    # 清掉同一品牌的重复历史候选，只保留最早一条
    duplicates = conn.execute(
        """SELECT merchant_norm FROM subscriptions WHERE family_id = ?
           GROUP BY merchant_norm HAVING COUNT(*) > 1""",
        (family_id,),
    ).fetchall()
    for item in duplicates:
        ids = conn.execute(
            "SELECT id FROM subscriptions WHERE family_id = ? AND merchant_norm = ? ORDER BY id",
            (family_id, item["merchant_norm"]),
        ).fetchall()
        for extra in ids[1:]:
            conn.execute("DELETE FROM subscriptions WHERE id = ?", (extra["id"],))
    unconfirmed = conn.execute(
        "SELECT COUNT(*) AS c FROM subscriptions WHERE family_id = ? AND status = 'candidate'", (family_id,)
    ).fetchone()["c"]
    if unconfirmed:
        _insert(
            conn,
            family_id=family_id,
            user_id=user_id,
            type_="subscription",
            title="发现可能的自动续费",
            body=f"AI 从近期扣款中识别出 {unconfirmed} 个疑似订阅。确认后会持续提醒，不会替你取消。",
            dedup_key=f"subscription:{date.today().strftime('%Y-%m')}",
            severity="normal",
            due_date=date.today().isoformat(),
            action_url="/reminders",
            meta={"candidates": candidates[:5]},
        )
    return created


def check_repayments(conn, family_id: int, user_id: int | None = None) -> int:
    cards = conn.execute(
        "SELECT * FROM accounts WHERE family_id = ? AND repayment_day IS NOT NULL", (family_id,)
    ).fetchall()
    created = 0
    today = date.today()
    for card in cards:
        day_no = int(card["repayment_day"])
        if day_no >= today.day:
            due = clamp_day(today.year, today.month, day_no)
        else:
            next_month = shift_month(month_key(today), 1)
            year, mon = map(int, next_month.split("-"))
            due = clamp_day(year, mon, day_no)
        days_left = (due - today).days
        if days_left not in (0, 1, 3):
            continue
        title = f"{card['alias']} {'今天' if days_left == 0 else f'{days_left} 天后'}到期"
        body = f"{due.month}月{due.day}日需还约 ¥{card['bill_cents'] / 100:,.2f}。\
本版本只做提醒，不代操作还款。"
        if _insert(
            conn,
            family_id=family_id,
            user_id=card["owner_user_id"],
            type_="repayment",
            title=title,
            body=body,
            dedup_key=f"repay:{card['id']}:{due.isoformat()}:{days_left}",
            severity="high" if days_left <= 1 else "normal",
            due_date=due.isoformat(),
            action_url="/ledger?type=repayment",
            meta={"account_id": card["id"], "days_left": days_left, "bill_cents": card["bill_cents"]},
        ):
            created += 1
    return created


def scan_all(conn, family_id: int, user_id: int | None = None) -> dict:
    repay = check_repayments(conn, family_id, user_id)
    budgets = check_budgets(conn, family_id, user_id=user_id)
    subs = detect_subscriptions(conn, family_id, user_id)
    first_month = detect_first_month_subscriptions(conn, family_id, user_id)
    return {"repayment": repay, "budget": budgets, "subscription": subs, "first_month": first_month}


def on_transaction_created(conn, family_id: int, user_id: int, txn_date: str) -> None:
    month = txn_date[:7]
    check_budgets(conn, family_id, month=month, user_id=user_id)
    detect_subscriptions(conn, family_id, user_id)
    detect_first_month_subscriptions(conn, family_id, user_id)


def on_transactions_imported(conn, family_id: int, user_id: int, txn_ids: list[int]) -> dict:
    if not txn_ids:
        return {"budget": 0, "subscription": 0, "first_month": 0}
    placeholders = ",".join("?" for _ in txn_ids)
    months = conn.execute(
        f"SELECT DISTINCT substr(txn_date, 1, 7) AS month FROM transactions WHERE id IN ({placeholders})",
        txn_ids,
    ).fetchall()
    budgets = 0
    for row in months:
        budgets += check_budgets(conn, family_id, month=row["month"], user_id=user_id)
    subscriptions = detect_subscriptions(conn, family_id, user_id)
    first_month = detect_first_month_subscriptions(conn, family_id, user_id)
    return {"budget": budgets, "subscription": subscriptions, "first_month": first_month}


def serialize_reminder(row) -> dict:
    return {
        "id": row["id"],
        "type": row["type"],
        "title": row["title"],
        "body": row["body"],
        "severity": row["severity"],
        "status": row["status"],
        "due_date": row["due_date"],
        "action_url": row["action_url"],
        "created_at": row["created_at"],
        "read_at": row["read_at"],
        "meta": json.loads(row["meta_json"] or "{}"),
    }
