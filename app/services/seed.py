"""演示数据。所有日期相对今天生成，因此任何时候启动都能看到「本月」数据。"""
from __future__ import annotations

import json
import random
from datetime import date, datetime, timezone

from ..db import db
from .text import SYSTEM_CATEGORIES, clamp_day, dedup_hash, month_key, shift_month


def now_iso() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def seed_categories(conn) -> None:
    for index, (code, name, icon, color, direction, aliases) in enumerate(SYSTEM_CATEGORIES):
        conn.execute(
            """INSERT OR IGNORE INTO categories(code, name, icon, color, direction, sort)
               VALUES (?, ?, ?, ?, ?, ?)""",
            (code, name, icon, color, direction, index * 10),
        )


def _category_ids(conn) -> dict[str, int]:
    return {row["code"]: row["id"] for row in conn.execute("SELECT id, code FROM categories")}


def _account_ids(conn) -> dict[str, int]:
    return {row["alias"]: row["id"] for row in conn.execute("SELECT id, alias FROM accounts")}


def _insert_txn(
    conn,
    *,
    family_id: int,
    owner_id: int,
    category_id: int,
    amount_cents: int,
    day: date,
    merchant: str,
    item: str,
    account_id: int | None,
    account_alias: str,
    source: str = "import",
    visible: bool = True,
    direction: str = "expense",
    txn_time: str = "12:30",
) -> int | None:
    channel = account_alias
    digest = dedup_hash(family_id, amount_cents, day.isoformat(), merchant, channel, direction)
    try:
        cur = conn.execute(
            """INSERT INTO transactions(
                family_id, owner_user_id, account_id, category_id, direction, amount_cents,
                txn_date, txn_time, merchant, merchant_norm, item, source, visible_to_partner,
                status, dedup_hash, created_at, updated_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'active', ?, ?, ?)""",
            (
                family_id, owner_id, account_id, category_id, direction, amount_cents,
                day.isoformat(), txn_time, merchant, merchant, item, source, int(visible),
                digest, now_iso(), now_iso(),
            ),
        )
        return int(cur.lastrowid)
    except Exception:
        # 重复种子数据直接跳过
        return None


def seed_demo() -> None:
    with db() as conn:
        seed_categories(conn)
        if conn.execute("SELECT COUNT(*) AS c FROM users").fetchone()["c"]:
            return

        today = date.today()
        current_month = month_key(today)
        created = now_iso()

        user_a = conn.execute(
            "INSERT INTO users(mobile, name, avatar_color, created_at) VALUES (?, ?, ?, ?)",
            ("13800138000", "林知夏", "#0E6B4F", created),
        ).lastrowid
        user_b = conn.execute(
            "INSERT INTO users(mobile, name, avatar_color, created_at) VALUES (?, ?, ?, ?)",
            ("13900139000", "周予安", "#C07A55", created),
        ).lastrowid

        family_id = conn.execute(
            """INSERT INTO families(name, creator_id, invite_token, invite_expires_at,
                default_visibility, created_at)
               VALUES (?, ?, ?, ?, 'smart', ?)""",
            ("林家和账房", user_a, "HOME-2026", "2027-12-31T23:59:59+08:00", created),
        ).lastrowid

        conn.execute(
            """INSERT INTO family_members(family_id, user_id, role, default_visibility, joined_at)
               VALUES (?, ?, 'owner', 'smart', ?), (?, ?, 'member', 'smart', ?)""",
            (family_id, user_a, created, family_id, user_b, created),
        )

        accounts = [
            (family_id, user_a, "credit", "招商银行信用卡", "6028", 28, 428050, "#174C3C"),
            (family_id, user_b, "huabei", "花呗", None, 9, 168240, "#C2744C"),
            (family_id, user_a, "credit", "中信银行信用卡", "9912", 18, 238600, "#5A6B78"),
            (family_id, user_a, "debit", "招商银行储蓄卡", "3386", None, 0, "#92704A"),
            (family_id, user_b, "wallet", "微信零钱", None, None, 0, "#4D7C60"),
        ]
        for account in accounts:
            conn.execute(
                """INSERT INTO accounts(family_id, owner_user_id, type, alias, tail_no,
                    repayment_day, bill_cents, color, created_at)
                   VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                (*account, created),
            )
        acc = _account_ids(conn)
        cats = _category_ids(conn)

        # 本月：覆盖餐饮/居家/交通/购物/娱乐等，制造真实的预算压力与订阅周期。
        current = [
            (1, user_a, "home", 680000, "房租", "10月房租", "招商银行储蓄卡", True, "09:12"),
            (2, user_b, "food", 38650, "盒马鲜生", "周末采购", "花呗", True, "10:24"),
            (3, user_a, "telecom", 12900, "中国移动", "手机套餐", "招商银行信用卡", True, "08:46"),
            (4, user_a, "transport", 4200, "滴滴出行", "通勤打车", "招商银行信用卡", True, "19:08"),
            (4, user_a, "food", 6300, "麦当劳", "工作日午餐", "微信零钱", True, "12:28"),
            (5, user_a, "food", 2990, "瑞幸咖啡", "生椰拿铁", "微信零钱", True, "09:03"),
            (5, user_b, "shopping", 3850, "全家便利店", "日用品", "花呗", True, "21:14"),
            (6, user_b, "food", 6800, "美团外卖", "加班晚餐", "花呗", True, "20:12"),
            (7, user_a, "home", 58000, "万科物业", "10月物业费", "招商银行储蓄卡", True, "15:22"),
            (7, user_b, "food", 3600, "喜茶", "下午茶", "花呗", True, "16:40"),
            (8, user_a, "food", 3500, "星巴克", "美式咖啡", "招商银行信用卡", True, "10:15"),
            (9, user_b, "shopping", 39900, "优衣库", "秋季针织衫", "花呗", True, "18:32"),
            (9, user_a, "food", 4200, "老乡鸡", "午餐", "微信零钱", True, "12:18"),
            (10, user_a, "salary", 3200000, "知夏科技有限公司", "10月工资", "招商银行储蓄卡", True, "09:00"),
            (11, user_a, "food", 46800, "海底捞", "家庭聚餐", "招商银行信用卡", True, "19:20"),
            (11, user_b, "transport", 5800, "高德打车", "加班回家", "花呗", True, "22:06"),
            (12, user_b, "transport", 600, "上海地铁", "地铁通勤", "微信零钱", True, "08:42"),
            (13, user_a, "shopping", 26800, "淘宝", "厨房收纳", "招商银行信用卡", True, "21:33"),
            (13, user_a, "food", 2800, "Manner咖啡", "拿铁", "微信零钱", True, "09:26"),
            (14, user_b, "food", 42860, "盒马鲜生", "一周食材", "花呗", True, "11:08"),
            (15, user_b, "salary", 2400000, "予安设计工作室", "10月工资", "招商银行储蓄卡", True, "09:10"),
            (15, user_b, "bonus", 300000, "予安设计工作室", "项目奖金", "招商银行储蓄卡", True, "09:12"),
            (16, user_a, "fun", 2500, "腾讯视频", "VIP连续包月", "招商银行信用卡", True, "10:00"),
            (16, user_a, "food", 26800, "盒马鲜生", "水果与牛奶", "招商银行信用卡", True, "18:26"),
            (17, user_a, "health", 12800, "同仁堂", "常备药", "招商银行信用卡", True, "14:20"),
            (18, user_a, "transport", 30000, "中国石化", "加油", "招商银行信用卡", True, "08:35"),
            (18, user_a, "food", 7200, "美团外卖", "周五晚餐", "微信零钱", True, "19:54"),
            (18, user_a, "social", 50000, "婚礼礼金", "朋友婚礼", "招商银行储蓄卡", True, "12:12"),
            (19, user_b, "food", 8600, "美团外卖", "周末午餐", "花呗", True, "12:42"),
            (19, user_a, "food", 5600, "鲜丰水果", "水果", "微信零钱", True, "17:10"),
            (20, user_b, "fun", 1500, "网易云音乐", "黑胶VIP", "花呗", True, "11:12"),
            (20, user_b, "telecom", 5000, "中国联通", "流量包", "花呗", True, "13:26"),
            (21, user_b, "fun", 9800, "万达影城", "电影票两张", "花呗", True, "20:10"),
            (21, user_a, "invest", 28632, "余额宝", "理财收益", "招商银行储蓄卡", True, "07:30"),
            (21, user_a, "shopping", 65800, "山姆会员店", "月度囤货", "招商银行信用卡", True, "16:24"),
            (22, user_a, "shopping", 59900, "京东", "家用净水器滤芯", "招商银行信用卡", True, "21:06"),
            (22, user_b, "transport", 2000, "停车场", "停车费", "微信零钱", True, "18:48"),
            (23, user_a, "home", 32600, "国家电网", "电费与燃气", "招商银行储蓄卡", True, "09:52"),
            (23, user_a, "food", 8900, "M Stand", "咖啡豆", "招商银行信用卡", False, "10:34"),
            (24, user_b, "education", 1900, "微信读书", "月度会员", "花呗", True, "22:16"),
            (24, user_b, "food", 8800, "鲜丰水果", "水果", "花呗", True, "18:05"),
            (25, user_b, "food", 32800, "海底捞", "朋友聚餐", "花呗", True, "19:38"),
            (26, user_b, "food", 3200, "瑞幸咖啡", "生椰拿铁", "花呗", True, "08:55"),
            (26, user_b, "other", 68000, "花艺工作室", "花艺课", "花呗", False, "15:20"),
        ]
        for day_no, owner, cat_code, amount, merchant, item, account_alias, visible, txn_time in current:
            if day_no > today.day:
                continue
            _insert_txn(
                conn,
                family_id=family_id,
                owner_id=owner,
                category_id=cats[cat_code],
                amount_cents=amount,
                day=date(today.year, today.month, day_no),
                merchant=merchant,
                item=item,
                account_id=acc.get(account_alias),
                account_alias=account_alias,
                source="import" if day_no % 3 else "manual",
                visible=visible,
                direction="income" if cat_code in {"salary", "bonus", "invest"} else "expense",
                txn_time=txn_time,
            )

        # 过去五个月的可比数据
        rng = random.Random(20261026)
        months = [shift_month(current_month, -i) for i in range(5, 0, -1)]
        for index, month in enumerate(months):
            year, mon = map(int, month.split("-"))
            factor = [1.03, 0.96, 1.08, 0.99, 1.05][index]
            records = [
                (1, user_a, "home", 680000, "房租", "月度房租", "招商银行储蓄卡", True),
                (2, user_b, "food", 33200 + rng.randint(0, 90) * 100, "盒马鲜生", "周末采购", "花呗", True),
                (3, user_a, "home", 36800, "国家电网", "水电燃气", "招商银行储蓄卡", True),
                (4, user_a, "telecom", 12900, "中国移动", "手机套餐", "招商银行信用卡", True),
                (5, user_a, "food", 28600 + rng.randint(0, 90) * 100, "海底捞", "家庭聚餐", "招商银行信用卡", True),
                (6, user_b, "food", 6800 + rng.randint(0, 30) * 100, "美团外卖", "晚餐", "花呗", True),
                (7, user_a, "transport", 28000 + rng.randint(0, 80) * 100, "中国石化", "加油", "招商银行信用卡", True),
                (8, user_b, "shopping", 29900 + rng.randint(0, 200) * 100, "优衣库", "日常衣物", "花呗", True),
                (9, user_b, "transport", 4200, "滴滴出行", "打车", "花呗", True),
                (10, user_a, "salary", 3200000, "知夏科技有限公司", "月度工资", "招商银行储蓄卡", True),
                (11, user_a, "fun", 2500, "腾讯视频", "VIP连续包月", "招商银行信用卡", True),
                (12, user_a, "food", 32800 + rng.randint(0, 100) * 100, "盒马鲜生", "食材采购", "招商银行信用卡", True),
                (13, user_b, "shopping", 19800 + rng.randint(0, 180) * 100, "淘宝", "家居小物", "花呗", True),
                (14, user_b, "food", 2500, "瑞幸咖啡", "咖啡", "花呗", True),
                (15, user_b, "salary", 2400000, "予安设计工作室", "月度工资", "招商银行储蓄卡", True),
                (16, user_b, "fun", 1500, "网易云音乐", "黑胶VIP", "花呗", True),
                (17, user_a, "health", 9800 + rng.randint(0, 50) * 100, "叮当快药", "家庭常备药", "招商银行信用卡", True),
                (18, user_a, "social", 30000 + rng.randint(0, 300) * 100, "红包礼金", "人情往来", "招商银行储蓄卡", True),
                (19, user_b, "education", 1900, "微信读书", "月度会员", "花呗", True),
                (20, user_b, "fun", 9800, "万达影城", "电影票", "花呗", True),
                (21, user_a, "shopping", 39900, "京东", "家居用品", "招商银行信用卡", True),
                (22, user_b, "other", 8800, "花店", "鲜花", "花呗", True),
                (23, user_a, "home", 58000, "万科物业", "物业费", "招商银行储蓄卡", True),
                (24, user_a, "food", 5200, "Manner咖啡", "咖啡", "微信零钱", True),
                (25, user_b, "food", 4200, "老乡鸡", "午餐", "花呗", True),
                (26, user_a, "transport", 6000, "上海地铁", "交通卡充值", "微信零钱", True),
                (27, user_b, "shopping", 25900, "无印良品", "收纳用品", "花呗", True),
                (28, user_a, "other", 52000, "花艺工作室", "花艺课", "招商银行信用卡", False),
            ]
            for day_no, owner, cat_code, amount, merchant, item, account_alias, visible in records:
                if cat_code in {"salary"}:
                    adjusted = amount
                elif cat_code in {"bonus", "invest"}:
                    adjusted = amount
                else:
                    adjusted = int(amount * factor / 100) * 100
                _insert_txn(
                    conn,
                    family_id=family_id,
                    owner_id=owner,
                    category_id=cats[cat_code],
                    amount_cents=adjusted,
                    day=clamp_day(year, mon, day_no),
                    merchant=merchant,
                    item=item,
                    account_id=acc.get(account_alias),
                    account_alias=account_alias,
                    source="import" if day_no % 2 else "manual",
                    visible=visible,
                    direction="income" if cat_code in {"salary", "bonus", "invest"} else "expense",
                    txn_time=f"{8 + day_no % 12:02d}:{10 + day_no * 3 % 50:02d}",
                )

        # 预算
        budgets = {
            "food": 300000,
            "transport": 120000,
            "shopping": 250000,
            "home": 850000,
            "fun": 80000,
            "health": 80000,
            "education": 30000,
            "social": 80000,
            "telecom": 20000,
            "other": 30000,
        }
        for code, amount in budgets.items():
            conn.execute(
                "INSERT INTO budgets(family_id, month, category_id, amount_cents, updated_at) VALUES (?, ?, ?, ?, ?)",
                (family_id, current_month, cats[code], amount, created),
            )
        conn.execute(
            "INSERT INTO budgets(family_id, month, category_id, amount_cents, updated_at) VALUES (?, ?, 0, 1900000, ?)",
            (family_id, current_month, created),
        )

        # 订阅候选：周期扣费 + 订阅类商户
        for merchant, cat_code, amount, owner in [
            ("腾讯视频", "fun", 2500, user_a),
            ("网易云音乐", "fun", 1500, user_b),
        ]:
            conn.execute(
                """INSERT INTO subscriptions(family_id, owner_user_id, merchant, merchant_norm,
                    amount_cents, cadence, last_date, status, source, created_at)
                   VALUES (?, ?, ?, ?, ?, 'monthly', ?, 'candidate', 'detected', ?)""",
                (family_id, owner, merchant, merchant, amount, today.isoformat(), created),
            )

        # 生成首批提醒
        _seed_reminders(conn, family_id, user_a, user_b, today, current_month)
        conn.execute(
            "INSERT INTO audit_logs(user_id, family_id, action, object_type, detail, created_at) VALUES (?, ?, 'seed', 'family', '演示家庭初始化', ?)",
            (user_a, family_id, created),
        )


def _seed_reminders(conn, family_id: int, user_a: int, user_b: int, today: date, month: str) -> None:
    created = now_iso()
    cards = conn.execute(
        "SELECT * FROM accounts WHERE family_id = ? AND repayment_day IS NOT NULL", (family_id,)
    ).fetchall()
    for card in cards:
        day_no = int(card["repayment_day"])
        if day_no >= today.day:
            due = clamp_day(today.year, today.month, day_no)
        else:
            next_month = shift_month(month, 1)
            year, mon = map(int, next_month.split("-"))
            due = clamp_day(year, mon, day_no)
        days_left = (due - today).days
        if days_left <= 3:
            title = f"{card['alias']}还款提醒"
            body = f"{due.month}月{due.day}日到期，账单约 ¥{card['bill_cents'] / 100:,.2f}。建议提前安排还款，避免逾期。"
            conn.execute(
                """INSERT OR IGNORE INTO reminders(family_id, user_id, type, title, body, severity,
                    status, dedup_key, due_date, action_url, meta_json, created_at)
                   VALUES (?, ?, 'repayment', ?, ?, 'high', 'pending', ?, ?, '/ledger?type=repayment', ?, ?)""",
                (
                    family_id, card["owner_user_id"], title, body,
                    f"repay:{card['id']}:{due.isoformat()}", due.isoformat(),
                    json.dumps({"account_id": card["id"], "bill_cents": card["bill_cents"]}, ensure_ascii=False),
                    created,
                ),
            )

    # 预算阈值提醒：与线上入账触发逻辑保持一致
    from .reminders import check_budgets

    check_budgets(conn, family_id, month, user_a)

    subs = conn.execute(
        "SELECT COUNT(*) AS c FROM subscriptions WHERE family_id = ? AND status = 'candidate'", (family_id,)
    ).fetchone()["c"]
    if subs:
        conn.execute(
            """INSERT OR IGNORE INTO reminders(family_id, user_id, type, title, body, severity,
                status, dedup_key, due_date, action_url, meta_json, created_at)
               VALUES (?, ?, 'subscription', '发现可能的自动续费', ?, 'normal', 'pending', ?, ?, '/reminders', '{}', ?)""",
            (
                family_id, user_a,
                f"AI 从近几个月的扣款中识别出 {subs} 个疑似订阅，合计约 ¥40/月。确认后可纳入续费监控。",
                f"subscription:{month}", today.isoformat(), created,
            ),
        )

    # 一条已读的示例提醒（近 6 个月趋势分析）
    conn.execute(
        """INSERT OR IGNORE INTO reminders(family_id, user_id, type, title, body, severity,
            status, dedup_key, due_date, action_url, meta_json, created_at, read_at)
           VALUES (?, ?, 'insight', '9 月账单已生成', '上月可分析账目 26 笔，餐饮支出较 8 月下降 8%。点击查看月度报告。',
           'low', 'read', ?, ?, '/?month=last', '{}', ?, ?)""",
        (family_id, user_a, f"insight:{shift_month(month, -1)}", today.isoformat(), created, created),
    )
