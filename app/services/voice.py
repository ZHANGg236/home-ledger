"""一句话记账：受限槽位抽取。

设计原则：
- 只产出草稿，绝不直接入账；
- 检测到多笔时只澄清，不自动拆分；
- 金额统一用 Decimal 解析后转「分」，非法金额进入待确认；
- 不保存原始录音，只保存脱敏文本与槽位。
"""
from __future__ import annotations

import json
import re
import unicodedata
from datetime import date, timedelta
from decimal import Decimal, InvalidOperation

from ..db import db
from . import llm
from .brands import detect_brand
from .text import guess_category_code, mask_text, normalize_text, yuan_to_cents

CN_DIGITS = {"零": 0, "〇": 0, "一": 1, "二": 2, "两": 2, "三": 3, "四": 4, "五": 5, "六": 6, "七": 7, "八": 8, "九": 9}
CN_UNITS = {"十": 10, "百": 100, "千": 1000, "万": 10000}


def chinese_number(text: str) -> Decimal | None:
    if not text:
        return None
    if all(ch in CN_DIGITS or ch in CN_UNITS for ch in text):
        total = 0
        section = 0
        number = 0
        for ch in text:
            if ch in CN_DIGITS:
                number = CN_DIGITS[ch]
            elif ch in CN_UNITS:
                unit = CN_UNITS[ch]
                if unit == 10000:
                    section = (section + number) * unit
                    total += section
                    section = 0
                else:
                    section += (number or 1) * unit
                number = 0
        return Decimal(total + section + number)
    return None


def _sanitize(text: str) -> str:
    value = unicodedata.normalize("NFKC", text or "").strip()
    value = re.sub(r"(20\d{2})[年/\-.](\d{1,2})[月/\-.](\d{1,2})[日号]?", " ", value)
    value = re.sub(r"\d{1,2}月\d{1,2}[日号]", " ", value)
    value = re.sub(r"\d{1,2}[:：]\d{2}", " ", value)
    value = re.sub(r"(?<![\d.])(?:19|20)\d{2}(?![\d.])", " ", value)
    value = re.sub(r"(大前天|前天|昨天|昨日|今天|今日|今早|昨晚|今晚|早上|上午|中午|下午|晚上|上周[一二三四五六日天])", " ", value)
    return value.strip()


CN_NUM_CHARS = "零〇一二两三四五六七八九十百千万"
AMOUNT_UNIT = r"(?:元|圆|块钱|块)"
_SPEND_CUE = r"(?:花了|花掉|花费|花|付了|支付|消费|实付|一共|总共|合计|价格|买单|用了)"


def _chinese_amount(number_text: str, tail_text: str = "", half: bool = False) -> Decimal | None:
    value = chinese_number(number_text)
    if value is None:
        return None
    if half:
        return value + Decimal("0.5")
    if tail_text:
        tail = chinese_number(tail_text)
        if tail is not None and 0 < tail < 10:
            return value + tail / Decimal(10)
    return value


def _extract_amounts(sanitized: str) -> tuple[list[tuple[Decimal, str]], list[tuple[Decimal, str]]]:
    """返回 (强金额候选, 弱金额候选)，强候选带匹配上下文。"""
    strong: list[tuple[Decimal, str]] = []
    weak: list[tuple[Decimal, str]] = []
    occupied: list[tuple[int, int]] = []

    # 1) 阿拉伯数字 + 货币单位，支持 3块5 / 3块5毛 / 3块半
    for match in re.finditer(
        rf"({_SPEND_CUE})?\s*([0-9]+(?:\.[0-9]{{1,2}})?)\s*{AMOUNT_UNIT}(?:\s*([0-9])(?![0-9])\s*(?:毛|角)?|\s*(半))?",
        sanitized,
    ):
        raw = Decimal(match.group(2))
        if match.group(3):
            raw += Decimal(f"0.{match.group(3)}")
        elif match.group(4):
            raw += Decimal("0.5")
        strong.append((raw, match.group(0).strip()))
        occupied.append(match.span())

    # 2) 中文数字 + 货币单位，支持 三块 / 十五块 / 三块五 / 三块半
    for match in re.finditer(
        rf"({_SPEND_CUE})?\s*([{CN_NUM_CHARS}]+)\s*{AMOUNT_UNIT}(?:\s*([{CN_NUM_CHARS}])(?:\s*(?:毛|角))?|\s*(半))?",
        sanitized,
    ):
        value = _chinese_amount(match.group(2), match.group(3) or "", bool(match.group(4)))
        if value and value > 0:
            strong.append((value, match.group(0).strip()))
            occupied.append(match.span())

    # 3) 纯角/毛：五毛、三毛
    for match in re.finditer(rf"([0-9]|[{CN_NUM_CHARS}])\s*(?:毛|角)(?![子])", sanitized):
        if any(start <= match.start() < end for start, end in occupied):
            continue
        token = match.group(1)
        value = Decimal(token) / 10 if token.isdigit() else (chinese_number(token) or Decimal(0)) / 10
        if value > 0:
            strong.append((value, match.group(0)))
            occupied.append(match.span())

    # 4) 明确的实付/花了/花/总共后裸数字
    for match in re.finditer(rf"(?:实付|花了|花|付了|一共|总共|合计)\s*([0-9]+(?:\.[0-9]{{1,2}})?)", sanitized):
        if any(start <= match.start(1) < end for start, end in occupied):
            continue
        strong.append((Decimal(match.group(1)), match.group(0)))
        occupied.append(match.span())

    # 4b) 「花了三十」「花三十五」这类无单位中文金额
    for match in re.finditer(rf"(?:实付|花了|花|付了|一共|总共|合计)\s*([{CN_NUM_CHARS}]+)", sanitized):
        if any(start <= match.start(1) < end for start, end in occupied):
            continue
        value = chinese_number(match.group(1))
        if value and 0 < value < 10_000_000:
            strong.append((value, match.group(0)))
            occupied.append(match.span())

    # 4b2) 人均 / 每人 / 每位后的金额
    for match in re.finditer(rf"(?:人均|每人|每位|平均每人)\s*([0-9]+(?:\.[0-9]{{1,2}})?|[{CN_NUM_CHARS}]+)", sanitized):
        if any(start <= match.start(1) < end for start, end in occupied):
            continue
        token = match.group(1)
        value = Decimal(token) if token[0].isdigit() else chinese_number(token)
        if value and 0 < value < 10_000_000:
            strong.append((value, match.group(0)))
            occupied.append(match.span())

    # 4c) 「今天买烤串三十」这类句尾中文金额
    tail_match = re.search(rf"([{CN_NUM_CHARS}]+)\s*[，,。！!；;]?$", sanitized.strip())
    if tail_match and not any(start <= tail_match.start(1) < end for start, end in occupied):
        prefix = sanitized.strip()[:tail_match.start(1)]
        if re.search(r"(?:买|购|吃|喝|点|拿|要|订|充|花了?)\s*[^，,。]{0,12}$", prefix):
            value = chinese_number(tail_match.group(1))
            if value and 0 < value < 10_000_000:
                strong.append((value, tail_match.group(0).strip()))
                occupied.append(tail_match.span())

    # 5) 无单位的裸数字：只作为弱候选，降低数量词误判
    for match in re.finditer(r"(?<![\d.])([0-9]+(?:\.[0-9]{1,2})?)(?![\d.])", sanitized):
        if any(start <= match.start() < end for start, end in occupied):
            continue
        suffix = sanitized[match.end(): match.end() + 2]
        if re.match(r"[个杯份张次人斤克件瓶盒袋只条包]", suffix):
            continue
        weak.append((Decimal(match.group(1)), match.group(0)))

    # 去掉重复金额
    seen: set[str] = set()
    unique_strong: list[tuple[Decimal, str]] = []
    for value, ctx in strong:
        key = str(value)
        if value > 0 and key not in seen:
            unique_strong.append((value, ctx))
            seen.add(key)
    if not unique_strong:
        for value, ctx in weak[-1:]:
            if value > 0:
                unique_strong.append((value, ctx))
    return unique_strong, weak


def _extract_date(text: str) -> date:
    today = date.today()
    if "大前天" in text:
        return today - timedelta(days=3)
    if "前天" in text:
        return today - timedelta(days=2)
    if "昨天" in text or "昨晚" in text or "昨日" in text:
        return today - timedelta(days=1)
    if "上周" in text:
        weekdays = {"一": 0, "二": 1, "三": 2, "四": 3, "五": 4, "六": 5, "日": 6, "天": 6}
        match = re.search(r"上周([一二三四五六日天])", text)
        if match:
            target = weekdays[match.group(1)]
            days_since_monday = today.weekday()
            last_monday = today - timedelta(days=days_since_monday + 7)
            return last_monday + timedelta(days=target)
        return today - timedelta(days=7)
    return today


def _extract_category(
    text: str,
    direction: str,
    conn,
    *,
    user_id: int | None = None,
    merchant: str = "",
    item: str = "",
) -> dict:
    if user_id:
        # 个人纠错规则 > 品牌知识库 > 关键词。用户改过一次后，语音也会跟着学会。
        from .categories import classify

        result = classify(
            conn,
            user_id=user_id,
            merchant=merchant,
            item=item or text,
            direction=direction,
            source="voice",
        )
        if result["source"] in {"personal_rule", "fingerprint"}:
            return {
                "id": result["id"],
                "code": result["code"],
                "name": result["name"],
                "icon": result["icon"],
                "color": result["color"],
                "confidence": result["confidence"],
                "source": result["source"],
                "candidates": result.get("candidates", []),
            }
    code, confidence, hit = guess_category_code(text, direction)
    row = conn.execute("SELECT id, code, name, icon, color FROM categories WHERE code = ?", (code,)).fetchone()
    if not row:
        row = conn.execute("SELECT id, code, name, icon, color FROM categories WHERE code = 'other'").fetchone()
    candidates = []
    if confidence < 0.75:
        # 给出两个候选，前端不锁定
        for fallback_code in ("food", "shopping"):
            candidate = conn.execute(
                "SELECT id, code, name, icon, color FROM categories WHERE code = ?", (fallback_code,)
            ).fetchone()
            if candidate:
                candidates.append(dict(candidate))
    return {
        "id": row["id"],
        "code": row["code"],
        "name": row["name"],
        "icon": row["icon"],
        "color": row["color"],
        "confidence": round(confidence if hit else 0.35, 2),
        "source": "keyword" if hit else "fallback",
        "candidates": candidates,
    }


def _strip_amount_text(text: str) -> str:
    value = _sanitize(text)
    money = r"(?:[0-9]+(?:\.[0-9]{1,2})?|[" + CN_NUM_CHARS + r"]+)"
    tail = r"(?:\s*(?:[0-9]|[" + CN_NUM_CHARS + r"]|半)\s*(?:毛|角)?)?"
    value = re.sub(rf"{_SPEND_CUE}\s*{money}\s*{AMOUNT_UNIT}{tail}", "", value)
    value = re.sub(rf"{money}\s*{AMOUNT_UNIT}{tail}", "", value)
    value = re.sub(rf"{money}\s*(?:毛|角)", "", value)
    # 「花了三十」「花30」这类无单位金额
    value = re.sub(rf"{_SPEND_CUE}\s*{money}", "", value)
    value = re.sub(rf"(?:人均|每人|每位|平均每人)\s*{money}\s*{AMOUNT_UNIT}?", "", value)
    value = re.sub(r"(?:人均|每人|每位|平均每人)\s*", "", value)
    # 无货币单位的句尾金额：「买咖啡 28」；中文金额至少两个字，避免误删「统一」
    value = re.sub(r"(?<![个杯份张次人斤克件瓶盒袋只条包])(?<![\d.])\d+(?:\.\d{1,2})?(?![\d.])\s*$", "", value)
    value = re.sub(rf"[{CN_NUM_CHARS}]{{2,}}\s*$", "", value)
    value = re.sub(r"[，,。！!；;、\s]+", " ", value)
    return value.strip()


_ACTION_RE = re.compile(r"(?:买了|买|购了|购|开通了|开通|订阅了|订阅|续费了|续费|充值了|充值|拿了|拿|要了|要|点了|点|吃了|吃|喝了|喝|充了|充|订了|订|用了|用|叫了|叫)(.+)")


def _extract_item(text: str) -> str:
    value = _sanitize(text)
    matches = list(_ACTION_RE.finditer(value))
    if matches:
        value = matches[-1].group(1)
    else:
        # 「在/去/到 + 地点 + 买」但动作词没有宾语时，先去掉地点前缀
        value = re.sub(
            r"^(?:我|我们)?(?:在|去|到|从)\s*(?:楼下的?|附近的?|小区门口的?|公司楼下的?)?\s*[^，,。]{0,20}?(?:买|购|吃|喝|消费|花|付|拿|取|充|订)",
            "",
            value,
        )
    # 原因通常放在动作之前，例如「口渴去便利店买了…」
    value = re.sub(
        r"^(?:因为|由于)?(?:有点|感觉)?(?:口渴|饿了|肚子饿|嘴馋|困了|想喝|想吃|顺便|路过|家里没了|没[吃买]...)",
        "",
        value,
    )
    value = _strip_amount_text(value)
    value = re.sub(r"^(?:我|我们)?(?:去|到|在|从)\s*", "", value)
    value = re.sub(r"^(?:了|的|地|得|然后|顺便|又|再|就|才|买了|买|购了|购|开通了|开通|订阅了|订阅|续费了|续费|充值了|充值|吃了|吃|喝了|喝|点了|点|拿了|拿|要了|要|用了|用|叫了|叫)+", "", value)
    value = re.sub(r"^(?:点|些|一点儿|一点)", "", value)
    value = re.sub(r"(?:花了|付了|实付|一共|总共|合计|消费|支付)$", "", value).strip()
    value = re.sub(r"(?:了|的)$", "", value).strip()
    value = re.sub(r"^[，,。！!；;、\s]+|[，,。！!；;、\s]+$", "", value)
    return value[:40]


def _extract_merchant(text: str, item: str = "") -> str:
    value = _sanitize(text)
    brand = detect_brand(value)
    if brand:
        return brand["name"]
    # 在/去/到 + 地点 + 消费动作
    match = re.search(
        r"(?:在|去|到|从)\s*(?:楼下的?|附近的?|小区门口的?|公司楼下的?|单位旁边的?)?\s*"
        r"([\u4e00-\u9fa5A-Za-z0-9·]{1,18}?)(?:买|购|吃|喝|消费|花|付|拿|取|充|订)",
        value,
    )
    if match:
        merchant = re.sub(r"^(?:的|去|在|到|从)", "", match.group(1)).strip()
        if merchant:
            return merchant
    # 明确的门店后缀（没有动作词时）
    match = re.search(
        r"(?:在|去|到|从)?\s*(?:楼下的?|附近的?|小区门口的?)?\s*"
        r"([\u4e00-\u9fa5A-Za-z0-9·]{0,16}(?:便利店|超市|商店|小卖部|菜市场|水果店|药店|咖啡店|餐厅|饭店|面馆|商场|广场))",
        value,
    )
    if match:
        merchant = re.sub(r"^(?:在|去|到|从|的|楼下|附近|小区门口)", "", match.group(1)).strip()
        if merchant:
            return merchant
    # 没有动作词时，优先识别「正新鸡排」这类品牌 + 品类组合
    if not re.search(r"(?:买|购|吃|喝|消费|花|付|拿|取|充|订)", value):
        match = re.search(
            r"^([\u4e00-\u9fa5A-Za-z0-9·]{2,12}?(?:鸡排|炸鸡|麻辣烫|米线|烧烤|火锅|咖啡|茶饮|烘焙|药房|便利店|超市|商店))",
            value,
        )
        if match:
            return re.sub(r"(?:了|的)$", "", match.group(1)).strip()
    # 转账/给某人
    match = re.search(r"(?:给|转给)([\u4e00-\u9fa5A-Za-z0-9·]{2,12}?)(?:转|付|发|\s*[0-9])", value)
    if match:
        return match.group(1)
    # 常见品牌词直接作为商家
    brands = [
        "星巴克", "瑞幸", "麦当劳", "肯德基", "海底捞", "盒马", "山姆", "优衣库", "滴滴", "美团", "淘宝", "京东",
        "腾讯", "网易", "正新鸡排", "华莱士", "塔斯汀", "蜜雪冰城", "茶百道", "霸王茶姬", "古茗", "沪上阿姨", "绝味鸭脖",
        "全家", "罗森", "7-11",
    ]
    for brand in brands:
        if brand in value:
            return brand
    return ""


_REASON_WORDS = ("口渴", "饿了", "肚子饿", "嘴馋", "困了", "加班", "熬夜", "招待", "送礼", "家里没了", "没吃早饭", "没吃午饭", "没吃晚饭")


def _extract_note(text: str) -> str:
    value = _sanitize(text)
    match = re.search(r"(?:因为|为了|原因[:：]?)\s*([^，,。；;]+)", value)
    if match:
        reason = _strip_amount_text(match.group(1)).strip(" ，,。；;")
        reason = re.split(r"(?:开通|订阅|续费|充值|购买|买|购|花|付|去|到|在|用了)", reason)[0].strip()
        if reason:
            return reason[:30]
    for word in _REASON_WORDS:
        if word in value:
            return word
    return ""


def _resolve_reason(text: str, explicit: str) -> tuple[str, str, dict | None]:
    """显式原因优先；否则按品牌类型给一个可编辑的推测原因。"""
    brand = detect_brand(text)
    if explicit:
        return explicit, "explicit", brand
    if brand:
        return brand["reason"], "inferred", brand
    return "", "", brand


def _extract_period(text: str) -> tuple[str, str]:
    for label, clock in (
        ("早上", "08:00"), ("早晨", "08:00"), ("上午", "10:00"), ("中午", "12:00"),
        ("下午", "15:00"), ("晚上", "19:00"), ("今晚", "20:00"), ("夜宵", "21:00"),
    ):
        if label in text:
            return label, clock
    return "", "12:00"


def _date_prefix(day: date) -> str:
    today = date.today()
    if day == today:
        return "今天"
    if day == today - timedelta(days=1):
        return "昨天"
    return f"{day.month}月{day.day}日"


_GENERIC_PURPOSES = {"", "一笔消费", "一笔费用", "消费", "支出", "付款", "买东西", "花费", "花销"}
_ACTIVITY_ACTIONS = {
    "露营": "去露营", "旅行": "去旅行", "旅游": "去旅游", "看电影": "去看电影",
    "看演出": "去看演出", "演唱会": "去看演唱会", "健身": "去健身", "爬山": "去爬山",
    "徒步": "去徒步", "游泳": "去游泳", "按摩": "去按摩", "理发": "去理发",
    "洗车": "去洗车", "停车": "停车", "加油": "加油", "打车": "打车",
    "房租": "交房租", "学费": "交学费", "培训": "参加培训", "看病": "去看病", "体检": "去体检",
}


def _purpose_of(item: str) -> str:
    value = (item or "").strip(" ，,·。；;")
    return "" if value in _GENERIC_PURPOSES or value.startswith("一笔") else value


def _expense_type(category: dict) -> dict | None:
    if not category:
        return None
    if category.get("code") in {"other", "other_income"}:
        return None
    if category.get("confidence", 0) < 0.7:
        return None
    return {
        "id": category.get("id"),
        "name": category.get("name"),
        "confidence": category.get("confidence", 0),
    }


def _missing_fields(amount_cents: int | None, purpose: str, expense_type: dict | None) -> list[str]:
    missing: list[str] = []
    if not amount_cents:
        missing.append("amount")
    if not purpose:
        missing.append("purpose")
    if not expense_type:
        missing.append("expense_type")
    return missing


def _missing_label(field: str) -> str:
    return {"amount": "具体金额", "purpose": "费用用途", "expense_type": "费用类型"}.get(field, field)


def _complete_sentence(
    *,
    item: str,
    merchant: str,
    amount_cents: int | None,
    direction: str,
    category: dict,
    txn_date: date,
    period: str,
    note: str,
    note_source: str = "explicit",
) -> str:
    """把口语补齐成可读的完整账目句，不虚构用户没说的商家或金额。"""
    when = f"{_date_prefix(txn_date)}{period}"
    purpose = _purpose_of(item)
    if not purpose:
        money = f"¥{amount_cents / 100:,.2f}" if amount_cents else "金额待补充"
        return f"{when}，你有一笔{'收入' if direction == 'income' else '支出'} {money}，费用用途待补充，费用类型待确认。"
    if direction == "income":
        action = f"在{merchant}收到" if merchant else "收到"
        object_text = purpose
        money_part = f"收入 ¥{amount_cents / 100:,.2f}" if amount_cents else "金额待补充"
    else:
        activity = next((verb for keyword, verb in _ACTIVITY_ACTIONS.items() if keyword in purpose), None)
        membership = any(word in purpose.lower() for word in ("会员", "vip", "年卡", "季卡", "月卡", "订阅", "plus", "pro"))
        if membership and purpose.endswith("会员店"):
            action = f"在{merchant or purpose}消费"
            object_text = ""
        elif membership:
            action = "订阅了" if category.get("code") == "digital" else "开通了"
            object_text = purpose
        elif activity:
            action = activity
            object_text = ""
        elif purpose.startswith(("吃", "喝", "买", "看", "玩", "做", "订")):
            action = purpose
            object_text = ""
        elif merchant and (purpose == merchant or purpose.startswith(merchant)):
            action = f"在{merchant}消费"
            object_text = ""
        elif merchant:
            action = f"在{merchant}买了"
            object_text = purpose
        else:
            action = "买了"
            object_text = purpose
        money_part = f"花了 ¥{amount_cents / 100:,.2f}" if amount_cents else "金额待补充"
    category_name = category.get("name", "待确认") if _expense_type(category) else "待确认"
    sentence = f"{when}，你{action}{object_text}，{money_part}"
    if note:
        sentence += f"，{'推测原因' if note_source == 'inferred' else '原因'}：{note}"
    sentence += f"，费用类型为{category_name}。"
    return sentence


def _clean_item(item: str, merchant: str) -> str:
    value = (item or "").strip(" ，,·。；;")
    if merchant and not detect_brand(merchant):
        value = re.sub(rf"^(?:在|去|到|从)?\s*{re.escape(merchant)}\s*", "", value)
    value = re.sub(r"^(?:在|去|到|从)\s*(?:楼下的?|附近的?)?", "", value)
    value = re.sub(r"^(?:了|的|然后|顺便|又|再|就|才)+", "", value)
    value = value.strip(" ，,·。；;")
    return value


def _candidate_from_segment(segment: str, conn, direction: str, user_id: int) -> dict | None:
    amounts, _ = _extract_amounts(segment)
    if not amounts:
        return None
    amount = amounts[0][0]
    merchant = _extract_merchant(segment)
    item = _extract_item(segment)
    item = _clean_item(item, merchant)
    explicit_note = _extract_note(segment)
    note, note_source, brand = _resolve_reason(segment, explicit_note)
    if not item and not merchant:
        return None
    category = _extract_category(
        f"{merchant} {item} {note}", direction, conn,
        user_id=user_id, merchant=merchant, item=item,
    )
    return {
        "amount_yuan": float(amount),
        "amount_cents": yuan_to_cents(amount),
        "item": item or "一笔消费",
        "purpose": _purpose_of(item),
        "expense_type": _expense_type(category),
        "merchant": merchant,
        "note": note,
        "reason": note,
        "reason_source": note_source,
        "brand": brand,
        "category": category,
        "direction": direction,
    }


def _parse_voice_rules(text: str, user_id: int) -> dict:
    original = (text or "").strip()
    if not original:
        return {
            "status": "need_clarify",
            "message": "没听清，再说一句吧，比如「买咖啡 28」。",
            "missing": ["text"],
            "draft": None,
            "candidates": [],
        }
    if len(original) > 100:
        original = original[:100]

    direction = "income" if any(word in original for word in ("收入", "工资", "奖金", "报销", "退款", "收到")) else "expense"
    sanitized = _sanitize(original)
    amounts, weak = _extract_amounts(sanitized)
    txn_date = _extract_date(original)
    period, period_time = _extract_period(original)

    # 多笔判断：出现两个以上「带单位」金额，且文本中存在两个消费动作
    unit_amounts = re.findall(r"[0-9]+(?:\.[0-9]{1,2})?\s*(?:元|块钱|块)", sanitized)
    event_count = len(re.findall(r"(买|吃|喝|打车|花了|付了|消费|点|订|充)", sanitized))
    if len(unit_amounts) >= 2 and (event_count >= 2 or re.search(r"[，,；;].*[，,；;]", sanitized)):
        parts = [part for part in re.split(r"[，,；;]", sanitized) if part.strip()]
        candidates = []
        with db() as conn:
            for part in parts:
                candidate = _candidate_from_segment(part, conn, direction, user_id)
                if candidate:
                    candidates.append(candidate)
        if len(candidates) >= 2:
            return {
                "status": "need_clarify",
                "message": "听起来有两笔消费。一次只记一笔哦，先记哪一笔？",
                "missing": [],
                "draft": None,
                "candidates": candidates[:3],
                "raw_text": mask_text(original),
            }

    # 无货币单位的并列句：「早上咖啡 28，晚上打车 35」
    if len(amounts) <= 1:
        clauses = [part for part in re.split(r"[，,；;]", sanitized) if part.strip()]
        if len(clauses) >= 2:
            candidates = []
            with db() as conn:
                for part in clauses:
                    candidate = _candidate_from_segment(part, conn, direction, user_id)
                    if candidate:
                        candidates.append(candidate)
            if len(candidates) >= 2:
                return {
                    "status": "need_clarify",
                    "message": "听起来有两笔消费。一次只记一笔哦，先记哪一笔？",
                    "missing": [],
                    "draft": None,
                    "candidates": candidates[:3],
                    "raw_text": mask_text(original),
                }

    if not amounts:
        merchant = _extract_merchant(sanitized)
        item = _clean_item(_extract_item(sanitized), merchant)
        explicit_note = _extract_note(sanitized)
        note, note_source, brand = _resolve_reason(sanitized, explicit_note)
        with db() as conn:
            category = _extract_category(
                f"{merchant} {item} {note}", direction, conn,
                user_id=user_id, merchant=merchant, item=item,
            )
        final_item = item or merchant or "一笔消费"
        purpose = _purpose_of(final_item)
        expense_type = _expense_type(category)
        missing = _missing_fields(None, purpose, expense_type)
        return {
            "status": "draft",
            "message": "还缺：" + "、".join(_missing_label(field) for field in missing) + "。补上就能记账。",
            "missing": missing,
            "draft": {
                "amount_yuan": None,
                "amount_cents": None,
                "item": final_item,
                "purpose": purpose,
                "expense_type": expense_type,
                "merchant": merchant,
                "note": note,
                "reason": note,
                "reason_source": note_source,
                "brand": brand,
                "category": category,
                "direction": direction,
                "txn_date": txn_date.isoformat(),
                "txn_time": period_time,
                "period": period,
                "complete_sentence": _complete_sentence(
                    item=final_item, merchant=merchant, amount_cents=None, direction=direction,
                    category=category, txn_date=txn_date, period=period, note=note,
                    note_source=note_source,
                ),
                "confidence": 0.35,
                "warning": "",
            },
            "candidates": [],
            "raw_text": mask_text(original),
        }

    amount = amounts[0][0]
    amount_cents = yuan_to_cents(amount) if amount > 0 else None
    warning = ""
    if amount <= 0:
        warning = "金额需要大于 0，请确认。"
    elif amount > Decimal("10000000"):
        warning = "金额超过 1000 万，请确认是否输入有误。"
    if 0 < amount < Decimal("0.01"):
        warning = "金额过小，请确认。"

    merchant = _extract_merchant(sanitized)
    item = _clean_item(_extract_item(sanitized), merchant)
    explicit_note = _extract_note(sanitized)
    note, note_source, brand = _resolve_reason(sanitized, explicit_note)
    final_item = item or merchant or "一笔消费"
    purpose = _purpose_of(final_item)
    with db() as conn:
        category = _extract_category(
            f"{merchant} {item} {note}", direction, conn,
            user_id=user_id, merchant=merchant, item=item,
        )
    expense_type = _expense_type(category)
    missing = _missing_fields(amount_cents, purpose, expense_type)
    if warning and "confirm_amount" not in missing:
        missing.append("confirm_amount")

    draft = {
        "amount_yuan": float(amount) if amount > 0 else None,
        "amount_cents": amount_cents,
        "item": final_item,
        "purpose": purpose,
        "expense_type": expense_type,
        "merchant": merchant,
        "note": note,
        "reason": note,
        "reason_source": note_source,
        "brand": brand,
        "category": category,
        "direction": direction,
        "txn_date": txn_date.isoformat(),
        "txn_time": period_time,
        "period": period,
        "complete_sentence": _complete_sentence(
            item=final_item,
            merchant=merchant,
            amount_cents=amount_cents,
            direction=direction,
            category=category,
            txn_date=txn_date,
            period=period,
            note=note,
            note_source=note_source,
        ),
        "confidence": round(0.95 if (merchant and purpose and expense_type) else 0.9 if purpose else 0.64, 2),
        "warning": warning,
    }

    message = "已识别金额、费用用途和费用类型，请确认后入账。"
    if missing:
        labels = [_missing_label(field) for field in missing if field != "confirm_amount"]
        if labels:
            message = "还缺：" + "、".join(labels) + "。补全后再确认。"
        elif warning:
            message = warning

    return {
        "status": "draft",
        "message": message,
        "missing": missing,
        "draft": draft,
        "candidates": [],
        "raw_text": mask_text(original),
    }


def _parse_voice_llm(text: str, user_id: int) -> dict:
    """LLM 主路径：只负责理解，金额必须与原话候选一致。"""
    original = (text or "").strip()[:100]
    if not original:
        raise llm.LLMError("empty text")
    sanitized = _sanitize(original)
    candidates, _ = _extract_amounts(sanitized)
    if not candidates:
        raise llm.LLMError("no amount candidate in text")
    unit_amounts = re.findall(r"[0-9]+(?:\.[0-9]{1,2})?\s*(?:元|块钱|块)", sanitized)
    event_count = len(re.findall(r"(买|吃|喝|打车|花了|付了|消费|点|订|充|开通|订阅|续费)", sanitized))
    if len(unit_amounts) >= 2 and (event_count >= 2 or re.search(r"[，,；;].*[，,；;]", sanitized)):
        raise llm.LLMError("multiple transactions need clarification")

    with db() as conn:
        rows = conn.execute(
            "SELECT id, code, name, icon, color, direction FROM categories ORDER BY sort"
        ).fetchall()
        categories = [dict(row) for row in rows]
        category_text = "\n".join(
            f"- {row['code']} / {row['name']} / {row['direction']}" for row in rows
        )
        system = f"""你是家庭记账解析器。只输出 JSON 对象，不要 Markdown，不要解释。
今天日期：{date.today().isoformat()}

字段：
status: "draft" 或 "need_clarify"
amount_yuan: 数字，必须来自用户原话
direction: "expense" 或 "income"
item: 费用用途/买了什么；未知时用商家
merchant: 品牌/门店；未知为空字符串
category_code: 必须从下面列表选择
txn_date: YYYY-MM-DD
txn_time: HH:MM
note: 原因，例如追剧、听音乐、聚餐；可推断
reason_source: "explicit" 或 "inferred"
confidence: 0 到 1

分类列表：
{category_text}

规则：
- 金额必须能在原话中找到，不能自己算或补；
- 视频会员原因优先“追剧/看视频”，音乐会员“听音乐”，音频会员“听书/听音频”；
- 海底捞、星巴克等餐饮品牌是消费场所，category_code=food；
- 山姆/盒马/京东PLUS 是购物会员，不是餐饮；
- 不确定就 status=need_clarify，不要硬猜；
- 多笔消费不要拆，status=need_clarify。"""
        user = f"用户原话：{original}"
        data = llm.chat_json(system, user)

    if data.get("status") == "need_clarify":
        raise llm.LLMError("model requested clarification")
    direction = str(data.get("direction") or "expense").strip()
    if direction not in {"expense", "income"}:
        direction = "expense"
    raw_amount = data.get("amount_cents", data.get("amount_yuan", data.get("amount")))
    if raw_amount is None:
        raise llm.LLMError("model missing amount")
    try:
        if "amount_cents" in data:
            amount_cents = int(raw_amount)
        else:
            amount_cents = yuan_to_cents(Decimal(str(raw_amount)))
    except (InvalidOperation, TypeError, ValueError) as exc:
        raise llm.LLMError("invalid model amount") from exc
    if not amount_cents or amount_cents <= 0:
        raise llm.LLMError("invalid model amount")
    allowed = {yuan_to_cents(value) for value, _ in candidates}
    if amount_cents not in allowed:
        raise llm.LLMError("model amount does not match original text")

    code = str(data.get("category_code") or "").strip()
    category = next((row for row in categories if row["code"] == code), None)
    if not category:
        name = str(data.get("category_name") or "").strip()
        category = next((row for row in categories if row["name"] == name), None)
    if not category or category["direction"] != direction:
        raise llm.LLMError("invalid model category")

    merchant = str(data.get("merchant") or "").strip()[:80]
    item = str(data.get("item") or data.get("purpose") or merchant).strip()[:120]
    if not item and merchant:
        item = merchant
    if not item:
        raise llm.LLMError("model missing purpose")
    brand = detect_brand(original)
    if not merchant and brand:
        merchant = brand["name"]
    note = str(data.get("note") or data.get("reason") or "").strip()[:200]
    reason_source = str(data.get("reason_source") or "").strip()
    if reason_source not in {"explicit", "inferred"}:
        reason_source = "explicit" if note else ("inferred" if brand else "")
    if not note and brand:
        note = brand["reason"]
        reason_source = "inferred"

    raw_day = str(data.get("txn_date") or date.today().isoformat())
    try:
        day = date.fromisoformat(raw_day)
    except ValueError as exc:
        raise llm.LLMError("invalid model date") from exc
    if day > date.today() or day < date.today() - timedelta(days=3650):
        raise llm.LLMError("model date out of range")

    raw_time = str(data.get("txn_time") or "")
    if not re.fullmatch(r"(?:[01]\d|2[0-3]):[0-5]\d", raw_time):
        _, fallback_time = _extract_period(original)
        raw_time = fallback_time

    confidence = data.get("confidence", 0.9)
    try:
        confidence = min(max(float(confidence), 0.5), 0.99)
    except (TypeError, ValueError):
        confidence = 0.9

    final_category = {**category, "confidence": confidence, "source": "llm", "candidates": []}
    purpose = _purpose_of(item)
    expense_type = _expense_type(final_category)
    missing = _missing_fields(amount_cents, purpose, expense_type)
    complete_sentence = _complete_sentence(
        item=item,
        merchant=merchant,
        amount_cents=amount_cents,
        direction=direction,
        category=final_category,
        txn_date=day,
        period="",
        note=note,
        note_source=reason_source or "explicit",
    )
    return {
        "status": "draft",
        "message": "已由模型识别，金额已与原话核对。" if not missing else "模型已识别，请补齐待确认字段。",
        "missing": missing,
        "draft": {
            "amount_yuan": amount_cents / 100,
            "amount_cents": amount_cents,
            "item": item,
            "purpose": purpose,
            "expense_type": expense_type,
            "merchant": merchant,
            "note": note,
            "reason": note,
            "reason_source": reason_source,
            "brand": brand,
            "category": final_category,
            "direction": direction,
            "txn_date": day.isoformat(),
            "txn_time": raw_time,
            "period": "",
            "complete_sentence": complete_sentence,
            "confidence": round(confidence, 2),
            "warning": "",
        },
        "candidates": [],
        "raw_text": mask_text(original),
        "engine": "llm",
    }


def parse_voice(text: str, user_id: int) -> dict:
    fallback_reason = ""
    result: dict | None = None
    if llm.enabled():
        try:
            result = _parse_voice_llm(text, user_id)
        except Exception as exc:
            fallback_reason = type(exc).__name__
    if result is None:
        result = _parse_voice_rules(text, user_id)
        result["engine"] = "rules"
        if fallback_reason:
            result["fallback_reason"] = fallback_reason
    elif result.get("draft"):
        result["engine"] = "llm"
    with db() as conn:
        draft = result.get("draft") or {}
        conn.execute(
            """INSERT INTO voice_parse_logs(user_id, text_masked, slots_json, is_multi, missing_json, created_at)
               VALUES (?, ?, ?, 0, ?, datetime('now'))""",
            (
                user_id,
                mask_text(text or ""),
                json.dumps({**draft, "engine": result.get("engine", "rules")}, ensure_ascii=False),
                json.dumps(result.get("missing", []), ensure_ascii=False),
            ),
        )
    return result
