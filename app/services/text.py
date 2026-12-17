"""文本归一、金额解析与分类规则。金额在这里始终以「分」的整数处理。"""
from __future__ import annotations

import hashlib
import re
import unicodedata
from datetime import date, datetime, timedelta
from decimal import Decimal, InvalidOperation
from typing import Iterable

from .brands import detect_brand

SYSTEM_CATEGORIES = [
    # code, name, icon, color, direction, aliases
    ("food", "餐饮", "🍜", "#D97745", "expense", ["餐饮", "吃饭", "外卖", "咖啡", "奶茶", "火锅", "早餐", "早饭", "早点", "午餐", "晚餐", "餐厅", "食堂", "烘焙", "鸡排", "炸鸡", "麻辣烫", "米线", "烧烤", "烤串", "串串", "撸串", "烤肉", "包子", "小笼包", "馒头", "油条", "豆浆", "煎饼", "粥", "面条", "炒饭", "盖饭", "汉堡", "披萨", "寿司", "水果", "面包", "蛋糕", "肉", "猪肉", "牛肉", "羊肉", "鸡肉", "买菜", "蔬菜", "生鲜"]),
    ("transport", "交通", "🚕", "#4E7D6C", "expense", ["交通", "打车", "地铁", "公交", "加油", "停车", "高铁", "机票", "滴滴"]),
    ("shopping", "购物", "🛍", "#B98445", "expense", ["购物", "网购", "淘宝", "京东", "衣服", "鞋", "数码", "超市", "便利店", "绿茶", "红茶", "饮料", "矿泉水", "零食", "日用品"]),
    ("home", "居家", "🏠", "#6E8B74", "expense", ["居家", "房租", "水电", "物业", "家具", "日用", "家政", "维修", "燃气"]),
    ("fun", "娱乐", "🎬", "#8C6A9E", "expense", ["娱乐", "电影", "视频", "音乐", "游戏", "演出", "旅行", "露营", "健身"]),
    ("health", "医疗", "💊", "#C55B5B", "expense", ["医疗", "医院", "药", "体检", "口腔", "挂号", "诊所"]),
    ("education", "教育", "📚", "#5B7FA3", "expense", ["教育", "书", "课程", "培训", "学费", "考试", "读书", "知识"]),
    ("digital", "数字服务", "💻", "#5F7E9E", "expense", ["数字服务", "云服务", "云存储", "网盘", "软件", "工具", "AI工具"]),
    ("social", "人情", "🎁", "#C18A5E", "expense", ["人情", "红包", "礼金", "礼物", "请客", "份子", "婚礼", "随礼"]),
    ("telecom", "通讯", "📱", "#72857A", "expense", ["通讯", "话费", "流量", "宽带", "移动", "联通", "电信"]),
    ("other", "其他", "···", "#9A9A8F", "expense", ["其他", "杂项", "未知"]),
    ("salary", "工资", "💼", "#2F7D5B", "income", ["工资", "薪水", "薪资", "发薪"]),
    ("bonus", "奖金", "🏆", "#C29A3B", "income", ["奖金", "年终奖", "绩效", "补贴"]),
    ("invest", "理财收益", "📈", "#48736A", "income", ["理财", "利息", "分红", "收益"]),
    ("other_income", "其他收入", "🧾", "#7C8B80", "income", ["其他收入", "退款", "报销", "转入"]),
]

CATEGORY_ALIASES: dict[str, str] = {}
for _code, _name, _icon, _color, _direction, _aliases in SYSTEM_CATEGORIES:
    CATEGORY_ALIASES[_name] = _code
    for _alias in _aliases:
        CATEGORY_ALIASES[_alias] = _code


def normalize_text(value: str | None) -> str:
    text = unicodedata.normalize("NFKC", value or "").lower().strip()
    text = re.sub(r"[\s\u3000]+", "", text)
    text = re.sub(r"[（）()【】\[\]·•,，。.\-_/\\|]", "", text)
    return text


def normalize_merchant(value: str | None) -> str:
    text = normalize_text(value)
    for prefix in ("支付宝", "财付通", "微信支付", "微信", "银联", "云闪付"):
        if text.startswith(prefix) and len(text) > len(prefix):
            text = text[len(prefix):]
    text = re.sub(r"(有限责任公司|股份有限公司|有限公司|分公司|旗舰店|专营店|官方店|门店)$", "", text)
    return text[:60]


def fingerprint(merchant: str | None, channel: str = "") -> str:
    base = f"{normalize_merchant(merchant)}|{normalize_text(channel)}"
    return hashlib.sha1(base.encode("utf-8")).hexdigest()[:24]


def dedup_hash(
    family_id: int,
    amount_cents: int,
    txn_date: str,
    merchant: str,
    channel: str = "",
    direction: str = "",
    external_id: str = "",
) -> str:
    base = f"{family_id}|{amount_cents}|{txn_date}|{normalize_merchant(merchant)}|{normalize_text(channel)}|{direction}"
    if external_id:
        # 微信/支付宝的交易单号能区分「同一天、同商家、同金额」的两笔真实交易
        base += f"|ext:{normalize_text(external_id)}"
    return hashlib.sha256(base.encode("utf-8")).hexdigest()


def parse_money(value: object) -> int | None:
    """将「元」字符串/数字解析为分；拒绝零、负数和无法确定的值。"""
    if value is None:
        return None
    if isinstance(value, int):
        cents = value * 100
        return cents if cents > 0 else None
    if isinstance(value, float):
        cents = int(Decimal(str(value)) * 100)
        return cents if cents > 0 else None
    raw = unicodedata.normalize("NFKC", str(value)).strip()
    if not raw:
        return None
    negative = raw.startswith("-") or ("支出" in raw and "收入" not in raw)
    cleaned = re.sub(r"[¥￥,，\s元块钱人民币RMBrmb]", "", raw)
    cleaned = cleaned.replace("−", "-")
    match = re.search(r"-?\d+(?:\.\d{1,2})?", cleaned)
    if not match:
        return None
    try:
        amount = Decimal(match.group(0))
    except InvalidOperation:
        return None
    if negative:
        amount = -abs(amount)
    if amount <= 0:
        return None
    cents = int((amount * 100).quantize(Decimal("1")))
    return cents if cents > 0 else None


def parse_date(value: object, default: date | None = None) -> date | None:
    if value is None or value == "":
        return default
    if isinstance(value, datetime):
        return value.date()
    if isinstance(value, date):
        return value
    raw = unicodedata.normalize("NFKC", str(value)).strip()
    if not raw:
        return default
    if raw in {"今天", "今日"}:
        return date.today()
    if raw in {"昨天", "昨日"}:
        return date.today() - timedelta(days=1)
    if raw in {"前天"}:
        return date.today() - timedelta(days=2)
    raw = raw.replace("年", "-").replace("月", "-").replace("日", "")
    raw = raw.replace("/", "-").replace(".", "-")
    for fmt in ("%Y-%m-%d %H:%M:%S", "%Y-%m-%d %H:%M", "%Y-%m-%d", "%m-%d", "%Y%m%d"):
        try:
            parsed = datetime.strptime(raw[:19], fmt).date()
            if fmt == "%m-%d":
                parsed = parsed.replace(year=date.today().year)
            return parsed
        except ValueError:
            continue
    match = re.search(r"(20\d{2})[-/](\d{1,2})[-/](\d{1,2})", raw)
    if match:
        try:
            return date(int(match.group(1)), int(match.group(2)), int(match.group(3)))
        except ValueError:
            return default
    return default


def detect_direction(text: str | None, amount: int | None = None) -> str:
    value = normalize_text(text)
    if value in {"贷", "贷方", "c", "credit"}:
        return "income"
    if value in {"借", "借方", "d", "debit"}:
        return "expense"
    if any(word in value for word in ("收入", "入账", "收到", "退款", "工资", "奖金", "报销", "转入")):
        return "income"
    if amount is not None and amount < 0:
        return "expense"
    return "expense"


def guess_category_code(text: str, direction: str = "expense") -> tuple[str, float, str]:
    haystack = normalize_text(text)
    if direction == "expense":
        brand = detect_brand(haystack)
        if brand:
            return brand["category"], 0.99, brand["name"]
    best: tuple[str, float, str] = ("other", 0.35, "")
    for code, name, _icon, _color, cat_direction, aliases in SYSTEM_CATEGORIES:
        if cat_direction != direction:
            continue
        for alias in aliases:
            key = normalize_text(alias)
            if key and key in haystack:
                score = 0.88 if alias != "其他" else 0.3
                # 更长的命中词更可靠
                score += min(len(key) / 100, 0.06)
                if score > best[1]:
                    best = (code, score, alias)
    if direction == "income" and best[0] == "other":
        best = ("other_income", 0.4, "")
    return best


def category_id_map(conn) -> dict[str, int]:
    rows = conn.execute("SELECT id, code FROM categories").fetchall()
    return {row["code"]: row["id"] for row in rows}


def category_name_map(conn) -> dict[int, str]:
    rows = conn.execute("SELECT id, name FROM categories").fetchall()
    return {row["id"]: row["name"] for row in rows}


def mask_text(text: str) -> str:
    """去除手机号、卡号等敏感信息，用于日志。"""
    value = re.sub(r"1[3-9]\d{9}", "1**********", text)
    value = re.sub(r"(?<!\d)(\d{4})[ -]?(\d{4})[ -]?(\d{4})[ -]?(\d{4})(?!\d)", r"\1****\3****", value)
    return value[:300]


def parse_voice_amounts(text: str) -> list[Decimal]:
    """提取口语金额候选，避开日期、时间和「几笔」等数字。"""
    normalized = unicodedata.normalize("NFKC", text)
    normalized = re.sub(r"20\d{2}[-年/.]\d{1,2}[-月/.]\d{1,2}日?", " ", normalized)
    normalized = re.sub(r"\d{1,2}月\d{1,2}[日号]?", " ", normalized)
    normalized = re.sub(r"\d{1,2}[:：]\d{2}", " ", normalized)
    normalized = re.sub(r"(?<![\d.])(?:19|20)\d{2}(?![\d.])", " ", normalized)
    values: list[Decimal] = []
    # 支持「28块5」「12元8」
    for match in re.finditer(r"(\d+(?:\.\d{1,2})?)\s*(?:元|块|块钱)(?:\s*(\d)(?!\d))?", normalized):
        base = Decimal(match.group(1))
        if match.group(2):
            base += Decimal(f"0.{match.group(2)}")
        values.append(base)
    if not values:
        for match in re.finditer(r"[¥￥]\s*(\d+(?:\.\d{1,2})?)", normalized):
            values.append(Decimal(match.group(1)))
    if not values:
        for match in re.finditer(r"(?<![\d.])(\d+(?:\.\d{1,2})?)(?![\d.])", normalized):
            # 无单位的裸数字只在不含时间/日期语境时接受
            values.append(Decimal(match.group(1)))
    # 去重后返回，保留顺序
    unique: list[Decimal] = []
    for value in values:
        if value > 0 and value not in unique:
            unique.append(value)
    return unique


def yuan_to_cents(value: Decimal | float | int | str) -> int:
    decimal = Decimal(str(value))
    return int((decimal * 100).quantize(Decimal("1")))


def cents_to_yuan(cents: int) -> str:
    return f"{cents / 100:.2f}"


def month_key(value: date | None = None) -> str:
    value = value or date.today()
    return value.strftime("%Y-%m")


def shift_month(key: str, delta: int) -> str:
    year, month = map(int, key.split("-"))
    index = year * 12 + (month - 1) + delta
    return f"{index // 12:04d}-{index % 12 + 1:02d}"


def month_bounds(key: str) -> tuple[str, str]:
    year, month = map(int, key.split("-"))
    start = date(year, month, 1)
    if month == 12:
        end = date(year + 1, 1, 1)
    else:
        end = date(year, month + 1, 1)
    return start.isoformat(), end.isoformat()


def clamp_day(year: int, month: int, day: int) -> date:
    import calendar

    return date(year, month, min(day, calendar.monthrange(year, month)[1]))


def display_month(key: str) -> str:
    year, month = map(int, key.split("-"))
    return f"{year}年{month}月"


def pick_alias_hits(text: str) -> list[str]:
    hits: list[str] = []
    haystack = normalize_text(text)
    for alias in CATEGORY_ALIASES:
        key = normalize_text(alias)
        if key and key in haystack and alias not in hits:
            hits.append(alias)
    return sorted(hits, key=len, reverse=True)
