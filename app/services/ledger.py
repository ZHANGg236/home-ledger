"""账目仓储与入账闸门。所有读取都经过可见性过滤。"""
from __future__ import annotations

import sqlite3
from datetime import date, datetime

from fastapi import HTTPException

from .categories import classify, default_visibility, learn_fingerprint, learn_merchant_rule
from .text import dedup_hash, month_key, normalize_merchant, parse_date, parse_money, shift_month

TXN_SELECT = """
SELECT t.*, c.name AS category_name, c.icon AS category_icon, c.color AS category_color,
       c.code AS category_code, u.name AS owner_name, u.avatar_color AS owner_color,
       a.alias AS account_alias, a.type AS account_type
FROM transactions t
LEFT JOIN categories c ON c.id = t.category_id
JOIN users u ON u.id = t.owner_user_id
LEFT JOIN accounts a ON a.id = t.account_id
"""


def visible_condition(viewer_id: int, alias: str = "t") -> str:
    return f"({alias}.owner_user_id = {int(viewer_id)} OR {alias}.visible_to_partner = 1)"


def can_view(row, viewer_id: int) -> bool:
    return row["owner_user_id"] == viewer_id or bool(row["visible_to_partner"])


def serialize(row, viewer_id: int) -> dict:
    mine = row["owner_user_id"] == viewer_id
    return {
        "id": row["id"],
        "direction": row["direction"],
        "amount_cents": row["amount_cents"],
        "txn_date": row["txn_date"],
        "txn_time": row["txn_time"],
        "merchant": row["merchant"],
        "item": row["item"],
        "note": row["note"],
        "source": row["source"],
        "visible_to_partner": bool(row["visible_to_partner"]),
        "visibility": "shared" if row["visible_to_partner"] else "private",
        "is_mine": mine,
        "owner": {"id": row["owner_user_id"], "name": row["owner_name"], "color": row["owner_color"]},
        "category": {
            "id": row["category_id"],
            "name": row["category_name"] or "其他",
            "icon": row["category_icon"] or "···",
            "color": row["category_color"] or "#9A9A8F",
            "code": row["category_code"] or "other",
        },
        "account": {
            "id": row["account_id"],
            "alias": row["account_alias"] or "未指定",
            "type": row["account_type"] or "other",
        },
        "created_at": row["created_at"],
    }


def get_visible(conn, txn_id: int, family_id: int, viewer_id: int) -> sqlite3.Row:
    row = conn.execute(TXN_SELECT + " WHERE t.id = ? AND t.family_id = ?", (txn_id, family_id)).fetchone()
    if not row:
        raise HTTPException(status_code=404, detail="账目不存在")
    if not can_view(row, viewer_id):
        # 不确认存在，防止通过 id 探测私密账目
        raise HTTPException(status_code=404, detail="账目不存在")
    return row


def list_transactions(
    conn,
    *,
    family_id: int,
    viewer_id: int,
    month: str | None = None,
    category_id: int | None = None,
    owner_id: int | None = None,
    direction: str | None = None,
    q: str | None = None,
    visibility: str | None = None,
    scope: str = "family",
    limit: int = 50,
    offset: int = 0,
) -> dict:
    where = ["t.family_id = ?", "t.status = 'active'", visible_condition(viewer_id)]
    params: list = [family_id]
    if month:
        where.append("substr(t.txn_date, 1, 7) = ?")
        params.append(month)
    if category_id:
        where.append("t.category_id = ?")
        params.append(category_id)
    if owner_id:
        if scope == "self":
            owner_id = viewer_id
        where.append("t.owner_user_id = ?")
        params.append(owner_id)
    if direction in {"expense", "income"}:
        where.append("t.direction = ?")
        params.append(direction)
    if visibility == "private":
        where.append("t.visible_to_partner = 0 AND t.owner_user_id = ?")
        params.append(viewer_id)
    elif visibility == "shared":
        where.append("t.visible_to_partner = 1")
    if q:
        where.append("(t.merchant LIKE ? OR t.item LIKE ? OR t.note LIKE ?)")
        like = f"%{q.strip()}%"
        params.extend([like, like, like])
    if scope == "self":
        where.append("t.owner_user_id = ?")
        params.append(viewer_id)
    clause = " WHERE " + " AND ".join(where)
    total = conn.execute(f"SELECT COUNT(*) AS c FROM transactions t{clause}", params).fetchone()["c"]
    rows = conn.execute(
        TXN_SELECT + clause + " ORDER BY t.txn_date DESC, t.txn_time DESC, t.id DESC LIMIT ? OFFSET ?",
        [*params, max(1, min(limit, 200)), max(0, offset)],
    ).fetchall()
    return {
        "items": [serialize(row, viewer_id) for row in rows],
        "total": total,
        "limit": limit,
        "offset": offset,
        "has_more": offset + len(rows) < total,
    }


def _next_time() -> str:
    return datetime.now().strftime("%H:%M")


def _get_category(conn, category_id: int | None, category_code: str | None) -> sqlite3.Row:
    row = None
    if category_id:
        row = conn.execute("SELECT * FROM categories WHERE id = ?", (category_id,)).fetchone()
    elif category_code:
        row = conn.execute("SELECT * FROM categories WHERE code = ?", (category_code,)).fetchone()
    if not row:
        row = conn.execute("SELECT * FROM categories WHERE code = 'other'").fetchone()
    return row


def create_transaction(
    conn,
    *,
    user: dict,
    family: dict,
    amount_cents: int | None = None,
    amount_yuan: float | str | None = None,
    direction: str = "expense",
    txn_date: str | date | None = None,
    txn_time: str | None = None,
    category_id: int | None = None,
    category_code: str | None = None,
    merchant: str = "",
    item: str = "",
    note: str = "",
    account_id: int | None = None,
    source: str = "manual",
    visible_to_partner: bool | None = None,
    client_txn_id: str | None = None,
    force: bool = False,
    dedup_override: str | None = None,
) -> dict:
    family_id = family["family_id"]
    user_id = user["id"]

    if amount_cents is None:
        amount_cents = parse_money(amount_yuan)
    if amount_cents is None or amount_cents <= 0:
        raise HTTPException(status_code=422, detail="金额必须大于 0")
    if amount_cents > 100_000_000_000:
        raise HTTPException(status_code=422, detail="金额超出合理范围")
    if direction not in {"expense", "income"}:
        raise HTTPException(status_code=422, detail="收支方向不合法")

    if client_txn_id:
        existing = conn.execute(
            "SELECT id FROM transactions WHERE owner_user_id = ? AND client_txn_id = ?",
            (user_id, client_txn_id),
        ).fetchone()
        if existing:
            row = get_visible(conn, existing["id"], family_id, user_id)
            return {"transaction": serialize(row, user_id), "idempotent": True, "duplicate": False}

    category = _get_category(conn, category_id, category_code)
    if category["direction"] != direction:
        raise HTTPException(status_code=422, detail="分类与收支方向不一致")

    day = parse_date(txn_date, default=date.today())
    if day is None:
        raise HTTPException(status_code=422, detail="日期格式无法识别")
    if day > date.today():
        raise HTTPException(status_code=422, detail="不能记录未来日期的账目")

    account = None
    if account_id:
        account = conn.execute(
            "SELECT * FROM accounts WHERE id = ? AND family_id = ?", (account_id, family_id)
        ).fetchone()
        if not account:
            raise HTTPException(status_code=404, detail="账户不存在")
    channel = account["alias"] if account else ""

    if visible_to_partner is None:
        visible_to_partner = default_visibility(conn, user_id, category["code"])

    digest = dedup_override or dedup_hash(family_id, amount_cents, day.isoformat(), merchant, channel, direction)
    duplicate = conn.execute(
        "SELECT id FROM transactions WHERE family_id = ? AND dedup_hash = ?", (family_id, digest)
    ).fetchone()
    if duplicate and not force:
        raise HTTPException(
            status_code=409,
            detail={"code": "DUPLICATE_TXN", "message": "检测到金额、日期与商家都相同的一笔账，已拦截重复入账。", "transaction_id": duplicate["id"]},
        )

    if force and duplicate:
        # 明确允许重复时加随机后缀，保留可追溯性
        import uuid

        digest = f"{digest[:48]}#{uuid.uuid4().hex[:8]}"

    created = datetime.now().isoformat(timespec="seconds")
    cur = conn.execute(
        """INSERT INTO transactions(
            family_id, owner_user_id, account_id, category_id, direction, amount_cents,
            txn_date, txn_time, merchant, merchant_norm, item, source, visible_to_partner,
            status, dedup_hash, client_txn_id, note, created_at, updated_at
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'active', ?, ?, ?, ?, ?)""",
        (
            family_id, user_id, account_id, category["id"], direction, amount_cents,
            day.isoformat(), txn_time or _next_time(), merchant.strip(), normalize_merchant(merchant),
            item.strip(), source, int(bool(visible_to_partner)), digest, client_txn_id,
            note.strip(), created, created,
        ),
    )
    txn_id = int(cur.lastrowid)
    # 确认入账本身就是一次人工标注：语音/手动记账确认后，记住商家分类。
    if source in {"voice", "manual"} and merchant.strip() and category["code"] not in {"other", "other_income"}:
        learn_merchant_rule(conn, user_id=user_id, merchant=merchant, category_id=int(category["id"]))
    conn.execute(
        "INSERT INTO audit_logs(user_id, family_id, action, object_type, object_id, detail, created_at) VALUES (?, ?, 'txn_create', 'transaction', ?, ?, ?)",
        (user_id, family_id, str(txn_id), f"amount={amount_cents};source={source}", created),
    )
    row = get_visible(conn, txn_id, family_id, user_id)
    return {"transaction": serialize(row, user_id), "idempotent": False, "duplicate": False, "budget_month": day.strftime("%Y-%m")}


def update_transaction(
    conn,
    *,
    user: dict,
    family: dict,
    txn_id: int,
    updates: dict,
) -> dict:
    row = get_visible(conn, txn_id, family["family_id"], user["id"])
    if row["owner_user_id"] != user["id"]:
        raise HTTPException(status_code=403, detail="只能修改自己记录的账目")

    fields: dict[str, object] = {}
    if "category_id" in updates and updates["category_id"] is not None:
        category = conn.execute("SELECT * FROM categories WHERE id = ?", (updates["category_id"],)).fetchone()
        if not category:
            raise HTTPException(status_code=422, detail="分类不存在")
        if category["direction"] != row["direction"]:
            raise HTTPException(status_code=422, detail="分类与收支方向不一致")
        fields["category_id"] = category["id"]
    if "merchant" in updates and updates["merchant"] is not None:
        fields["merchant"] = str(updates["merchant"]).strip()[:80]
        fields["merchant_norm"] = normalize_merchant(str(updates["merchant"]))
    if "item" in updates and updates["item"] is not None:
        fields["item"] = str(updates["item"]).strip()[:120]
    if "note" in updates and updates["note"] is not None:
        fields["note"] = str(updates["note"]).strip()[:200]
    if "visible_to_partner" in updates and updates["visible_to_partner"] is not None:
        fields["visible_to_partner"] = int(bool(updates["visible_to_partner"]))
    if "txn_date" in updates and updates["txn_date"]:
        day = parse_date(updates["txn_date"])
        if not day or day > date.today():
            raise HTTPException(status_code=422, detail="日期不合法")
        fields["txn_date"] = day.isoformat()
    if "amount_cents" in updates and updates["amount_cents"] is not None:
        if int(updates["amount_cents"]) <= 0:
            raise HTTPException(status_code=422, detail="金额必须大于 0")
        fields["amount_cents"] = int(updates["amount_cents"])
    if "txn_time" in updates and updates["txn_time"]:
        fields["txn_time"] = str(updates["txn_time"])[:5]

    if not fields:
        return {"transaction": serialize(row, user["id"])}

    fields["updated_at"] = datetime.now().isoformat(timespec="seconds")
    # 重建去重指纹
    new_amount = int(fields.get("amount_cents", row["amount_cents"]))
    new_date = str(fields.get("txn_date", row["txn_date"]))
    new_merchant = str(fields.get("merchant", row["merchant"]))
    channel = row["account_alias"] or ""
    new_hash = dedup_hash(family["family_id"], new_amount, new_date, new_merchant, channel, row["direction"])
    conflict = conn.execute(
        "SELECT id FROM transactions WHERE family_id = ? AND dedup_hash = ? AND id != ?",
        (family["family_id"], new_hash, txn_id),
    ).fetchone()
    if conflict:
        raise HTTPException(status_code=409, detail="修改后会与另一笔账重复，请检查金额与日期")
    fields["dedup_hash"] = new_hash

    assignments = ", ".join(f"{key} = ?" for key in fields)
    conn.execute(f"UPDATE transactions SET {assignments} WHERE id = ?", [*fields.values(), txn_id])

    if "category_id" in fields and fields["category_id"] != row["category_id"]:
        learn_merchant_rule(conn, user_id=user["id"], merchant=new_merchant, category_id=int(fields["category_id"]))
        if row["source"] in {"voice", "manual", "photo"}:
            learn_fingerprint(conn, user_id=user["id"], merchant=new_merchant, category_id=int(fields["category_id"]))
        conn.execute(
            "INSERT INTO audit_logs(user_id, family_id, action, object_type, object_id, detail, created_at) VALUES (?, ?, 'category_correct', 'transaction', ?, ?, datetime('now'))",
            (user["id"], family["family_id"], str(txn_id), f"{row['category_id']}->{fields['category_id']}"),
        )

    updated = get_visible(conn, txn_id, family["family_id"], user["id"])
    return {"transaction": serialize(updated, user["id"])}


def void_transaction(conn, *, user: dict, family: dict, txn_id: int) -> None:
    row = get_visible(conn, txn_id, family["family_id"], user["id"])
    if row["owner_user_id"] != user["id"]:
        raise HTTPException(status_code=403, detail="只能删除自己记录的账目")
    conn.execute(
        "UPDATE transactions SET status = 'voided', updated_at = ? WHERE id = ?",
        (datetime.now().isoformat(timespec="seconds"), txn_id),
    )
    conn.execute(
        "INSERT INTO audit_logs(user_id, family_id, action, object_type, object_id, detail, created_at) VALUES (?, ?, 'txn_void', 'transaction', ?, '', datetime('now'))",
        (user["id"], family["family_id"], str(txn_id)),
    )


def review_queue(conn, *, family_id: int, user_id: int, limit: int = 30) -> list[dict]:
    rows = conn.execute(
        """SELECT t.*, c.name AS category_name, c.icon AS category_icon, c.color AS category_color,
                  u.name AS owner_name
           FROM transactions t LEFT JOIN categories c ON c.id = t.category_id
           JOIN users u ON u.id = t.owner_user_id
           WHERE t.family_id = ? AND t.owner_user_id = ? AND t.status = 'active'
             AND (t.category_id IS NULL OR t.note LIKE '%needs_review%')
           ORDER BY t.txn_date DESC, t.id DESC LIMIT ?""",
        (family_id, user_id, limit),
    ).fetchall()
    result = []
    for row in rows:
        candidates = []
        for cat_code in ("food", "shopping", "transport"):
            cat = conn.execute("SELECT id, name, icon, color FROM categories WHERE code = ?", (cat_code,)).fetchone()
            if cat:
                candidates.append(dict(cat))
        result.append({
            "id": row["id"],
            "merchant": row["merchant"],
            "amount_cents": row["amount_cents"],
            "txn_date": row["txn_date"],
            "source": row["source"],
            "owner_name": row["owner_name"],
            "candidates": candidates,
        })
    return result
