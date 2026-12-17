"""分类融合：个人规则 > 收款码指纹 > 品牌/关键词 > 弱先验。"""
from __future__ import annotations

from datetime import datetime

from .text import guess_category_code, normalize_merchant

PERSONAL_KEYWORDS = {
    "food": ["果蔬", "水果", "菜场", "菜市场", "生鲜", "便利店", "面馆", "小吃", "早餐", "食堂", "烘焙", "咖啡"],
    "transport": ["停车", "洗车", "加油", "维修"],
    "home": ["五金", "家政", "维修", "水站"],
    "health": ["药房", "诊所", "口腔"],
}


def _category(conn, category_id: int) -> dict | None:
    row = conn.execute("SELECT id, code, name, icon, color FROM categories WHERE id = ?", (category_id,)).fetchone()
    return dict(row) if row else None


def _by_code(conn, code: str) -> dict | None:
    row = conn.execute("SELECT id, code, name, icon, color FROM categories WHERE code = ?", (code,)).fetchone()
    return dict(row) if row else None


def classify(
    conn,
    *,
    user_id: int,
    merchant: str = "",
    item: str = "",
    direction: str = "expense",
    channel: str = "",
    source: str = "import",
    txn_time: str = "12:00",
) -> dict:
    norm = normalize_merchant(merchant)
    text = f"{merchant} {item}".strip()

    # 1. 用户纠错形成的个人商家规则
    if norm:
        rule = conn.execute(
            "SELECT category_id FROM merchant_rules WHERE user_id = ? AND merchant_norm = ?",
            (user_id, norm),
        ).fetchone()
        if rule:
            category = _category(conn, rule["category_id"])
            if category:
                return {**category, "confidence": 0.99, "source": "personal_rule", "needs_review": False, "candidates": []}

    # 2. 个人收款码指纹
    if norm and (source in {"voice", "manual", "photo"} or "二维码" in text or "扫码" in text):
        fp = conn.execute(
            "SELECT category_id, hit_count FROM counterparty_fingerprints WHERE user_id = ? AND norm_name = ?",
            (user_id, norm),
        ).fetchone()
        if fp:
            category = _category(conn, fp["category_id"])
            if category:
                return {**category, "confidence": 0.95, "source": "fingerprint", "needs_review": False, "candidates": []}

    # 3. 关键词与品牌
    code, confidence, hit = guess_category_code(text, direction)
    category = _by_code(conn, code)
    if not category:
        category = _by_code(conn, "other_income" if direction == "income" else "other")
    needs_review = confidence < 0.7
    candidates = []
    if needs_review:
        for fallback in (["food", "shopping"] if direction == "expense" else ["salary", "other_income"]):
            item_cat = _by_code(conn, fallback)
            if item_cat:
                candidates.append(item_cat)

    # 4. 弱先验：个人收款码名称中存在明确关键词时，提高一点置信度（仍不单独决定）
    if source in {"voice", "manual", "photo"} and direction == "expense":
        for cat_code, keywords in PERSONAL_KEYWORDS.items():
            if any(word in text for word in keywords):
                candidate = _by_code(conn, cat_code)
                if candidate:
                    if category and category["id"] != candidate["id"]:
                        candidates = [category, candidate][:2]
                    category = candidate
                    confidence = max(confidence, 0.72)
                    needs_review = False
                    break

    return {
        **(category or {}),
        "confidence": round(float(confidence), 2),
        "source": "keyword" if hit else "fallback",
        "needs_review": needs_review,
        "candidates": candidates[:2],
    }


def learn_merchant_rule(conn, *, user_id: int, merchant: str, category_id: int) -> bool:
    norm = normalize_merchant(merchant)
    if not norm:
        return False
    conn.execute(
        """INSERT INTO merchant_rules(user_id, merchant_norm, category_id, created_at)
           VALUES (?, ?, ?, datetime('now'))
           ON CONFLICT(user_id, merchant_norm) DO UPDATE SET category_id = excluded.category_id""",
        (user_id, norm, category_id),
    )
    return True


def learn_fingerprint(conn, *, user_id: int, merchant: str, category_id: int, channel: str = "personal_qr") -> bool:
    norm = normalize_merchant(merchant)
    if not norm:
        return False
    from .text import fingerprint

    fp = fingerprint(merchant, channel)
    conn.execute(
        """INSERT INTO counterparty_fingerprints(user_id, fingerprint, norm_name, channel, category_id,
             source, hit_count, updated_at)
           VALUES (?, ?, ?, ?, ?, 'manual', 1, datetime('now'))
           ON CONFLICT(user_id, fingerprint) DO UPDATE SET
             category_id = excluded.category_id, hit_count = hit_count + 1,
             updated_at = datetime('now')""",
        (user_id, fp, norm, channel, category_id),
    )
    return True


def default_visibility(conn, user_id: int, category_code: str) -> bool:
    """smart 规则：共同类目默认共享，个人享乐类默认私密。"""
    member = conn.execute("SELECT default_visibility FROM family_members WHERE user_id = ?", (user_id,)).fetchone()
    rule = member["default_visibility"] if member else "smart"
    if rule == "shared":
        return True
    if rule == "private":
        return False
    return category_code not in {"shopping", "fun", "other"}
