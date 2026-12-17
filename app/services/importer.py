"""账单文件解析：CSV / Excel / ZIP / PDF 文本 / 图片（可选视觉模型）。

金额、日期等字段由确定性代码解析和校验；解析不确定的条目进入待确认，
绝不静默入账。原文件不在本地落盘，解析结果写入 import_batches / bill_raw_items。
"""
from __future__ import annotations

import csv
import io
import json
import re
import zipfile
from datetime import date, datetime, timedelta
from pathlib import Path
from xml.etree import ElementTree as ET

from fastapi import HTTPException

from ..config import VISION_API_KEY, VISION_BASE_URL, VISION_MODEL
from .categories import classify
from .text import (
    dedup_hash,
    detect_direction,
    mask_text,
    parse_date,
    parse_money,
    yuan_to_cents,
)

MAX_FILE_BYTES = 100 * 1024 * 1024
MAX_IMPORT_MB = MAX_FILE_BYTES // (1024 * 1024)
MAX_ROWS = 100_000
SUPPORTED_SUFFIXES = {".csv", ".txt", ".xlsx", ".zip", ".pdf", ".png", ".jpg", ".jpeg", ".webp"}

HEADER_ALIASES = {
    "time": ["交易时间", "交易创建时间", "付款时间", "创建时间", "交易日期", "日期", "时间", "入账时间"],
    "amount": ["金额(元)", "金额（元）", "金额", "交易金额", "支付金额", "发生额", "支出金额", "收入金额", "本次金额"],
    "direction": ["收/支", "收支", "收入/支出", "借贷标志"],
    "merchant": ["交易对方", "对方", "商户名称", "商户", "收款方", "商家", "交易对象", "对方户名", "收款人"],
    "item": ["商品说明", "商品", "备注", "摘要", "交易说明", "说明", "用途", "交易摘要"],
    "pay_method": ["支付方式", "收/付款方式", "付款方式", "账户", "交易渠道", "银行卡"],
    "status": ["当前状态", "交易状态", "状态"],
    "external_id": ["交易单号", "交易流水号", "流水号", "交易编号", "订单号"],
}


def _decode(content: bytes) -> str:
    if content.startswith((b"\xff\xfe", b"\xfe\xff")):
        try:
            return content.decode("utf-16")
        except UnicodeDecodeError:
            pass
    for encoding in ("utf-8-sig", "gb18030", "utf-8", "big5"):
        try:
            return content.decode(encoding)
        except UnicodeDecodeError:
            continue
    return content.decode("utf-8", errors="replace")


def _read_csv(content: bytes) -> list[list[str]]:
    text = _decode(content)
    sample = text[:4096]
    delimiter = ","
    try:
        dialect = csv.Sniffer().sniff(sample, delimiters=",\t;")
        delimiter = dialect.delimiter
    except csv.Error:
        if sample.count("\t") > sample.count(","):
            delimiter = "\t"
    reader = csv.reader(io.StringIO(text), delimiter=delimiter)
    return [[str(cell).strip() for cell in row] for row in reader]


def _xlsx_shared_strings(archive: zipfile.ZipFile) -> list[str]:
    try:
        root = ET.fromstring(archive.read("xl/sharedStrings.xml"))
    except KeyError:
        return []
    namespace = {"a": "http://schemas.openxmlformats.org/spreadsheetml/2006/main"}
    values: list[str] = []
    for item in root.findall("a:si", namespace):
        values.append("".join(node.text or "" for node in item.iter("{http://schemas.openxmlformats.org/spreadsheetml/2006/main}t")))
    return values


def _col_index(reference: str) -> int:
    match = re.match(r"([A-Z]+)", reference or "")
    if not match:
        return 0
    index = 0
    for char in match.group(1):
        index = index * 26 + (ord(char) - 64)
    return max(index - 1, 0)


def _sheet_rows(root, shared: list[str]) -> list[list[str]]:
    namespace = {"a": "http://schemas.openxmlformats.org/spreadsheetml/2006/main"}
    rows: list[list[str]] = []
    for row in root.findall(".//a:sheetData/a:row", namespace):
        values: dict[int, str] = {}
        for cell in row.findall("a:c", namespace):
            ref = cell.attrib.get("r", "A1")
            cell_type = cell.attrib.get("t", "")
            value_node = cell.find("a:v", namespace)
            inline_node = cell.find("a:is", namespace)
            value = ""
            if cell_type == "s" and value_node is not None:
                try:
                    value = shared[int(value_node.text or 0)]
                except (ValueError, IndexError):
                    value = ""
            elif cell_type == "inlineStr" and inline_node is not None:
                value = "".join(node.text or "" for node in inline_node.iter("{http://schemas.openxmlformats.org/spreadsheetml/2006/main}t"))
            elif value_node is not None:
                value = value_node.text or ""
            values[_col_index(ref)] = value.strip()
        if values:
            width = max(values) + 1
            rows.append([values.get(index, "") for index in range(width)])
        else:
            rows.append([])
    return rows


def _read_xlsx(content: bytes) -> list[list[str]]:
    """读取 Excel；真实账单常把明细放在第二/第三个 sheet，因此扫描全部工作表。"""
    try:
        with zipfile.ZipFile(io.BytesIO(content)) as archive:
            shared = _xlsx_shared_strings(archive)
            candidates = sorted(
                name for name in archive.namelist()
                if name.startswith("xl/worksheets/sheet") and name.endswith(".xml")
            )
            if not candidates:
                return []
            sheets: list[list[list[str]]] = []
            for sheet_name in candidates:
                try:
                    sheets.append(_sheet_rows(ET.fromstring(archive.read(sheet_name)), shared))
                except ET.ParseError:
                    continue
    except zipfile.BadZipFile:
        raise HTTPException(status_code=422, detail="Excel 文件损坏或格式不受支持")
    if not sheets:
        return []
    # 选择能识别出账单表头、且行数最多的 sheet
    best = sheets[0]
    best_score = -1
    for rows in sheets:
        try:
            header_index, _ = _find_header(rows)
            score = len(rows) - header_index
        except HTTPException:
            score = -1
        if score > best_score:
            best = rows
            best_score = score
    return best


def _find_header(rows: list[list[str]]) -> tuple[int, dict[str, int]]:
    for index, row in enumerate(rows[:80]):
        cells = [re.sub(r"\s+", "", str(cell)) for cell in row]
        if not any("金额" in cell for cell in cells):
            continue
        mapping: dict[str, int] = {}
        for key, aliases in HEADER_ALIASES.items():
            for col_index, cell in enumerate(cells):
                normalized = cell.replace("（", "(").replace("）", ")")
                if normalized in aliases or any(alias in normalized for alias in aliases if len(alias) >= 2):
                    mapping[key] = col_index
                    break
        if "time" in mapping and "amount" in mapping:
            if "direction" not in mapping:
                for col_index, cell in enumerate(cells):
                    if cell in {"交易类型", "类型", "交易类别"}:
                        mapping["direction"] = col_index
                        break
            return index, mapping
    sample = " / ".join(
        " | ".join(cell for cell in row if cell)[:120]
        for row in rows[:4]
        if any(row)
    )
    raise HTTPException(
        status_code=422,
        detail=(
            "未能识别账单表头：没有找到同时包含「交易时间」和「金额」的表头行。"
            "请确认上传的是微信「账单明细」导出的 CSV/Excel（不是转账截图或汇总页）。"
            + (f" 文件开头：{mask_text(sample)[:180]}" if sample else "")
        ),
    )


def _cell(row: list[str], mapping: dict[str, int], key: str, default: str = "") -> str:
    index = mapping.get(key)
    if index is None or index >= len(row):
        return default
    return str(row[index]).strip()


def _detect_source(filename: str, header_text: str) -> str:
    haystack = f"{filename} {header_text}"
    if "微信" in haystack or "当前状态" in haystack:
        return "wechat"
    if "支付宝" in haystack or "交易对方" in haystack:
        return "alipay"
    return "bank"


def _excel_serial_datetime(value: str) -> datetime | None:
    """Excel 日期单元格在 xlsx XML 里是 1899-12-30 起算的序列号。"""
    text = str(value or "").strip()
    try:
        serial = float(text)
    except (TypeError, ValueError):
        return None
    if not (20000 <= serial <= 80000):
        return None
    try:
        return datetime(1899, 12, 30) + timedelta(days=serial)
    except (OverflowError, ValueError):
        return None


def _parse_rows(rows: list[list[str]], filename: str) -> tuple[list[dict], list[dict]]:
    header_index, mapping = _find_header(rows)
    header_text = " ".join(str(cell) for cell in rows[header_index])
    source = _detect_source(filename, header_text)
    items: list[dict] = []
    errors: list[dict] = []
    seen: set[str] = set()

    for row_number, row in enumerate(rows[header_index + 1:], start=header_index + 2):
        if len(items) + len(errors) >= MAX_ROWS:
            errors.append({"row": row_number, "reason": f"单次最多解析 {MAX_ROWS:,} 行，后续行未处理", "raw": ""})
            break
        if not any(str(cell).strip() for cell in row):
            continue
        joined = " ".join(str(cell) for cell in row)
        if any(word in joined for word in ("合计", "总计", "共", "导出时间")):
            if not _cell(row, mapping, "time"):
                continue
        status = _cell(row, mapping, "status")
        if status and not any(
            word in status
            for word in (
                "成功", "已收钱", "对方已收钱", "已完成", "已入账", "交易成功", "已到账",
                "已转账", "已退款", "退款成功", "已收款", "已存入零钱", "等待对方确认收钱",
                "已全额退款", "对方已退还", "已退还", "部分退款",
            )
        ):
            errors.append({"row": row_number, "reason": f"交易状态为「{status}」，已跳过", "raw": mask_text(joined)[:120]})
            continue
        amount_raw = _cell(row, mapping, "amount")
        direction_raw = _cell(row, mapping, "direction")
        if direction_raw.strip() in {"", "/", "不计收支"} or "不计收支" in status:
            # 零钱提现、充值、还款等中性交易不计入家庭收支
            continue
        direction = detect_direction(direction_raw, parse_money(amount_raw))
        # 有些银行用负号表示支出
        amount_value = amount_raw.replace("-", "") if amount_raw.strip().startswith("-") else amount_raw
        amount_cents = parse_money(amount_value)
        if "收入" in direction_raw:
            direction = "income"
        if not amount_cents:
            errors.append({"row": row_number, "reason": "金额缺失或无法识别", "raw": mask_text(joined)[:120]})
            continue
        time_raw = _cell(row, mapping, "time")
        excel_datetime = _excel_serial_datetime(time_raw)
        if excel_datetime:
            txn_date = excel_datetime.date()
            txn_time = excel_datetime.strftime("%H:%M")
        else:
            txn_date = parse_date(time_raw)
            txn_time = "12:00"
            match = re.search(r"(\d{1,2}:\d{2}(?::\d{2})?)", time_raw)
            if match:
                txn_time = match.group(1)[:5]
        if not txn_date:
            errors.append({"row": row_number, "reason": "交易日期无法识别", "raw": mask_text(joined)[:120]})
            continue
        merchant = _cell(row, mapping, "merchant")
        item = _cell(row, mapping, "item")
        pay_method = _cell(row, mapping, "pay_method")
        external_id = _cell(row, mapping, "external_id")
        if not merchant and not item:
            errors.append({"row": row_number, "reason": "缺少商家或商品信息", "raw": mask_text(joined)[:120]})
            continue
        dedup = dedup_hash(0, amount_cents, txn_date.isoformat(), merchant, pay_method, direction, external_id)
        if dedup in seen:
            continue
        seen.add(dedup)
        confidence = 0.96
        reasons = []
        note = ""
        if status:
            if "等待" in status:
                confidence -= 0.25
                reasons.append(f"微信状态：{status}")
                note = f"微信状态：{status}"
            elif any(word in status for word in ("退款", "退还")):
                confidence -= 0.05
                reasons.append(f"微信状态：{status}")
                note = f"微信状态：{status}"
            elif status not in {"支付成功", "已完成", "已收钱", "对方已收钱", "已到账", "交易成功"}:
                note = f"微信状态：{status}"
        if not merchant:
            confidence -= 0.12
            reasons.append("缺少商家")
        if not pay_method:
            confidence -= 0.04
        items.append({
            "amount_cents": amount_cents,
            "amount_yuan": round(amount_cents / 100, 2),
            "direction": direction,
            "txn_date": txn_date.isoformat(),
            "txn_time": txn_time,
            "merchant": merchant,
            "item": item,
            "pay_method": pay_method,
            "source": source,
            "note": note,
            "external_id": external_id,
            "confidence": round(confidence, 2),
            "reason": "、".join(reasons) or None,
        })
    return items, errors


def _parse_pdf(content: bytes) -> tuple[list[dict], list[dict]]:
    try:
        from pypdf import PdfReader  # type: ignore
    except Exception:
        raise HTTPException(
            status_code=422,
            detail="当前环境未安装 PDF 解析组件。请上传 CSV/Excel，或将 PDF 账单截图后上传。",
        )
    reader = PdfReader(io.BytesIO(content))
    text = "\n".join(page.extract_text() or "" for page in reader.pages)
    # 按行抽取「日期 商家 金额」，只接受三个字段都明确的记录
    rows: list[list[str]] = []
    for line in text.splitlines():
        match = re.search(r"(20\d{2}[-/.]\d{1,2}[-/.]\d{1,2}).*?([\u4e00-\u9fa5A-Za-z0-9·]{2,30}).*?([-+]?\d+(?:\.\d{1,2})?)", line)
        if match:
            rows.append([match.group(1), match.group(2), match.group(3)])
    if not rows:
        raise HTTPException(status_code=422, detail="PDF 中未识别到结构化账单明细，请改用官方导出的 CSV/Excel。")
    return _parse_rows([["交易时间", "交易对方", "金额"], *rows], "bank.pdf")


def _vision_extract(content: bytes, filename: str) -> list[dict]:
    if not VISION_API_KEY:
        raise HTTPException(
            status_code=422,
            detail="图片账单识别需要配置视觉模型（HOMELEDGER_VISION_API_KEY）。当前可先用 CSV/Excel 导入，或载入示例账单体验完整流程。",
        )
    import base64

    import httpx

    mime = "image/png" if filename.lower().endswith(".png") else "image/jpeg"
    payload = {
        "model": VISION_MODEL,
        "messages": [
            {
                "role": "system",
                "content": "你是账单 OCR。只输出 JSON 数组，字段 amount（元，数字）、date（YYYY-MM-DD）、merchant、item、direction（expense/income）。金额无法确定时不要猜。",
            },
            {
                "role": "user",
                "content": [
                    {"type": "text", "text": "提取这张账单截图中的每一笔交易，无法确定的金额留空。"},
                    {"type": "image_url", "image_url": {"url": f"data:{mime};base64,{base64.b64encode(content).decode()}"}},
                ],
            },
        ],
        "temperature": 0,
        "response_format": {"type": "json_object"},
    }
    try:
        response = httpx.post(
            f"{VISION_BASE_URL.rstrip('/')}/chat/completions",
            headers={"Authorization": f"Bearer {VISION_API_KEY}"},
            json=payload,
            timeout=30,
        )
        response.raise_for_status()
        data = response.json()
        raw = data["choices"][0]["message"]["content"]
        parsed = json.loads(raw)
        records = parsed if isinstance(parsed, list) else parsed.get("items", [])
    except Exception as exc:
        raise HTTPException(status_code=502, detail=f"图片识别服务暂时不可用：{str(exc)[:80]}") from exc
    items: list[dict] = []
    for record in records if isinstance(records, list) else []:
        amount = parse_money(record.get("amount"))
        day = parse_date(record.get("date"))
        if not amount or not day:
            continue
        items.append({
            "amount_cents": amount,
            "amount_yuan": round(amount / 100, 2),
            "direction": record.get("direction") if record.get("direction") in {"expense", "income"} else "expense",
            "txn_date": day.isoformat(),
            "txn_time": "12:00",
            "merchant": str(record.get("merchant") or "")[:80],
            "item": str(record.get("item") or "")[:120],
            "pay_method": "",
            "source": "screenshot",
            "confidence": 0.86,
            "reason": "视觉模型识别，金额与分类需确认",
        })
    if not items:
        raise HTTPException(status_code=422, detail="未能从图片中识别到完整账目，请换一张更清晰的截图。")
    return items, []


def _parse_zip(content: bytes) -> tuple[list[dict], list[dict], str]:
    """微信/银行有时把账单导出为 ZIP，支持自动解包第一个可用明细文件。"""
    items: list[dict] = []
    errors: list[dict] = []
    source = "wechat"
    try:
        with zipfile.ZipFile(io.BytesIO(content)) as archive:
            infos = [info for info in archive.infolist() if not info.is_dir()]
            if any(info.flag_bits & 0x1 for info in infos):
                raise HTTPException(status_code=422, detail="账单 ZIP 设置了密码，请先解压后再上传 CSV/Excel。")
            total_uncompressed = sum(info.file_size for info in infos)
            if total_uncompressed > 4 * MAX_FILE_BYTES:
                raise HTTPException(status_code=413, detail="ZIP 解压后体积过大，请直接上传单个账单文件。")
            candidates = [
                info for info in infos
                if Path(info.filename).suffix.lower() in {".csv", ".txt", ".xlsx"}
            ]
            if not candidates:
                raise HTTPException(status_code=422, detail="ZIP 中没有找到 CSV/Excel 账单文件。")
            # 优先微信/账单命名的文件，其次取体积最大的
            candidates.sort(key=lambda info: (("微信" not in info.filename and "账单" not in info.filename, -info.file_size)))
            for info in candidates[:3]:
                raw = archive.read(info)
                suffix = Path(info.filename).suffix.lower()
                if suffix == ".xlsx":
                    parsed, failed = _parse_rows(_read_xlsx(raw), info.filename)
                else:
                    parsed, failed = _parse_rows(_read_csv(raw), info.filename)
                if "微信" in info.filename:
                    source = "wechat"
                items.extend(parsed)
                errors.extend(failed)
                if parsed:
                    break
    except zipfile.BadZipFile as exc:
        raise HTTPException(status_code=422, detail="ZIP 文件损坏，无法解压。") from exc
    if not items and not errors:
        raise HTTPException(status_code=422, detail="ZIP 中没有解析到账目。")
    return items, errors, source


def parse_upload(content: bytes, filename: str) -> tuple[list[dict], list[dict], str]:
    suffix = Path(filename).suffix.lower()
    if suffix not in SUPPORTED_SUFFIXES:
        raise HTTPException(status_code=422, detail="仅支持 CSV、Excel、ZIP、PDF 及 PNG/JPG/WebP 截图")
    if len(content) > MAX_FILE_BYTES:
        actual_mb = len(content) / 1024 / 1024
        raise HTTPException(
            status_code=413,
            detail=f"文件约 {actual_mb:.1f}MB，超过单文件 {MAX_IMPORT_MB}MB 限制。可解压后只上传账单 CSV，或按季度拆分。",
        )
    if len(content) == 0:
        raise HTTPException(status_code=422, detail="文件是空的，请重新导出账单。")
    if suffix in {".csv", ".txt"}:
        items, errors = _parse_rows(_read_csv(content), filename)
        source = "alipay" if "支付宝" in filename else "wechat" if "微信" in filename else "wechat"
    elif suffix == ".xlsx":
        items, errors = _parse_rows(_read_xlsx(content), filename)
        source = "alipay" if "支付宝" in filename else "wechat" if "微信" in filename else "bank"
    elif suffix == ".zip":
        return _parse_zip(content)
    elif suffix == ".pdf":
        items, errors = _parse_pdf(content)
        source = "bank"
    else:
        items, errors = _vision_extract(content, filename)
        source = "screenshot"
    if not items and not errors:
        raise HTTPException(status_code=422, detail="文件里没有可识别的账目")
    return items, errors, source


def create_batch(conn, *, user: dict, family: dict, filename: str, items: list[dict], errors: list[dict], source: str, client_batch_id: str | None) -> dict:
    family_id = family["family_id"]
    user_id = user["id"]
    if client_batch_id:
        existing = conn.execute(
            "SELECT id FROM import_batches WHERE user_id = ? AND client_batch_id = ?",
            (user_id, client_batch_id),
        ).fetchone()
        if existing:
            return get_batch(conn, batch_id=existing["id"], family_id=family_id)
    batch_id = conn.execute(
        """INSERT INTO import_batches(family_id, user_id, source, filename, status,
             total_cnt, success_cnt, fail_cnt, client_batch_id, created_at)
           VALUES (?, ?, ?, ?, 'parsed', ?, 0, ?, ?, datetime('now'))""",
        (family_id, user_id, source, filename[:120], len(items) + len(errors), len(errors), client_batch_id),
    ).lastrowid
    for item in items:
        category = classify(
            conn,
            user_id=user_id,
            merchant=item["merchant"],
            item=item["item"],
            direction=item["direction"],
            channel=item.get("pay_method", ""),
            source="import",
            txn_time=item.get("txn_time", "12:00"),
        )
        digest = dedup_hash(
            family_id,
            item["amount_cents"],
            item["txn_date"],
            item["merchant"],
            item.get("pay_method", ""),
            item["direction"],
            item.get("external_id", ""),
        )
        duplicate = conn.execute(
            "SELECT id FROM transactions WHERE family_id = ? AND dedup_hash = ?", (family_id, digest)
        ).fetchone()
        status = "duplicate" if duplicate else ("needs_review" if category.get("needs_review") or item["confidence"] < 0.7 else "pending")
        payload = {
            **item,
            "category": category,
            "duplicate_transaction_id": duplicate["id"] if duplicate else None,
        }
        conn.execute(
            """INSERT INTO bill_raw_items(batch_id, payload_json, amount_cents, direction, txn_date,
                 merchant, item, category_id, confidence, dedup_hash, status, reason, created_at)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, datetime('now'))""",
            (
                batch_id, json.dumps(payload, ensure_ascii=False), item["amount_cents"], item["direction"],
                item["txn_date"], item["merchant"], item["item"], category["id"], item["confidence"],
                digest, status, "疑似重复，已跳过" if duplicate else item.get("reason"),
            ),
        )
    return get_batch(conn, batch_id=int(batch_id), family_id=family_id)


def get_batch(conn, *, batch_id: int, family_id: int) -> dict:
    batch = conn.execute(
        "SELECT * FROM import_batches WHERE id = ? AND family_id = ?", (batch_id, family_id)
    ).fetchone()
    if not batch:
        raise HTTPException(status_code=404, detail="导入批次不存在")
    rows = conn.execute(
        """SELECT r.*, c.name AS category_name, c.icon AS category_icon, c.color AS category_color
           FROM bill_raw_items r LEFT JOIN categories c ON c.id = r.category_id
           WHERE r.batch_id = ? ORDER BY r.id""",
        (batch_id,),
    ).fetchall()
    items = []
    for row in rows:
        payload = json.loads(row["payload_json"])
        items.append({
            "id": row["id"],
            "amount_cents": row["amount_cents"],
            "amount_yuan": round((row["amount_cents"] or 0) / 100, 2),
            "direction": row["direction"],
            "txn_date": row["txn_date"],
            "merchant": row["merchant"],
            "item": row["item"],
            "pay_method": payload.get("pay_method", ""),
            "source": payload.get("source"),
            "confidence": row["confidence"],
            "status": row["status"],
            "reason": row["reason"],
            "category": {
                "id": row["category_id"],
                "name": row["category_name"],
                "icon": row["category_icon"],
                "color": row["category_color"],
            },
            "candidates": payload.get("category", {}).get("candidates", []),
            "duplicate_transaction_id": payload.get("duplicate_transaction_id"),
        })
    return {
        "batch_id": batch["id"],
        "status": batch["status"],
        "filename": batch["filename"],
        "source": batch["source"],
        "total": batch["total_cnt"],
        "fail": batch["fail_cnt"],
        "items": items,
        "duplicates": sum(1 for item in items if item["status"] == "duplicate"),
        "needs_review": sum(1 for item in items if item["status"] == "needs_review"),
    }


def confirm_batch(conn, *, user: dict, family: dict, batch_id: int, item_ids: list[int] | None, edits: list[dict]) -> dict:
    batch = conn.execute(
        "SELECT * FROM import_batches WHERE id = ? AND family_id = ?", (batch_id, family["family_id"])
    ).fetchone()
    if not batch:
        raise HTTPException(status_code=404, detail="导入批次不存在")
    if batch["user_id"] != user["id"]:
        raise HTTPException(status_code=403, detail="只能确认自己上传的账单")
    if batch["status"] == "done":
        summary = json.loads(batch["client_batch_id"] or "{}") if False else {}
        return {"batch_id": batch_id, "status": "done", "inserted": 0, "skipped": 0, "message": "该批次已确认入账"}

    edits_by_id = {int(edit["raw_id"]): edit for edit in edits if "raw_id" in edit}
    rows = conn.execute("SELECT * FROM bill_raw_items WHERE batch_id = ? ORDER BY id", (batch_id,)).fetchall()
    inserted = 0
    skipped = 0
    failed = 0
    inserted_ids: list[int] = []
    for row in rows:
        if item_ids is not None and row["id"] not in item_ids:
            continue
        if row["status"] in {"ignored", "merged"}:
            skipped += 1
            continue
        if row["status"] == "duplicate":
            skipped += 1
            continue
        payload = json.loads(row["payload_json"])
        edit = edits_by_id.get(row["id"], {})
        category_id = edit.get("category_id") or row["category_id"]
        visibility = edit.get("visible_to_partner")
        if visibility is None:
            member_rule = family.get("member", {}).get("default_visibility", "smart")
            if member_rule == "shared":
                visibility = True
            elif member_rule == "private":
                visibility = False
            else:
                category_row = conn.execute("SELECT code FROM categories WHERE id = ?", (category_id,)).fetchone()
                visibility = (category_row["code"] if category_row else "other") not in {"shopping", "fun", "other"}
        try:
            from .ledger import create_transaction

            result = create_transaction(
                conn,
                user=user,
                family=family,
                amount_cents=row["amount_cents"],
                direction=row["direction"],
                txn_date=row["txn_date"],
                txn_time=payload.get("txn_time"),
                category_id=category_id,
                merchant=row["merchant"] or "",
                item=row["item"] or "",
                note=payload.get("note", ""),
                account_id=edit.get("account_id"),
                source="import",
                visible_to_partner=bool(visibility),
                client_txn_id=f"batch-{batch_id}-raw-{row['id']}",
                dedup_override=row["dedup_hash"],
            )
            txn_id = result["transaction"]["id"]
            inserted += 1
            inserted_ids.append(txn_id)
            conn.execute("UPDATE bill_raw_items SET status = 'merged' WHERE id = ?", (row["id"],))
        except HTTPException as exc:
            if exc.status_code == 409:
                skipped += 1
                conn.execute("UPDATE bill_raw_items SET status = 'duplicate', reason = '确认时检测到重复' WHERE id = ?", (row["id"],))
            else:
                failed += 1
                conn.execute("UPDATE bill_raw_items SET status = 'needs_review', reason = ? WHERE id = ?", (str(exc.detail)[:160], row["id"]))
        except Exception:
            failed += 1
    conn.execute(
        "UPDATE import_batches SET status = 'done', success_cnt = ?, fail_cnt = ? WHERE id = ?",
        (inserted, failed, batch_id),
    )
    return {
        "batch_id": batch_id,
        "status": "done",
        "inserted": inserted,
        "skipped": skipped,
        "failed": failed,
        "transaction_ids": inserted_ids,
        "message": f"成功入账 {inserted} 笔" + (f"，跳过 {skipped} 笔" if skipped else "") + (f"，失败 {failed} 笔" if failed else ""),
    }


SAMPLE_ROWS = [
    ("交易时间", "交易类型", "交易对方", "商品", "收/支", "金额(元)", "支付方式", "当前状态"),
    ("{date} 08:40:12", "商户消费", "叮咚买菜", "早餐食材", "支出", "56.80", "微信零钱", "支付成功"),
    ("{date} 12:18:33", "商户消费", "肯德基", "工作日午餐", "支出", "39.00", "微信零钱", "支付成功"),
    ("{date} 18:52:01", "商户消费", "滴滴出行", "下班打车", "支出", "26.50", "零钱", "支付成功"),
    ("{date} 20:11:45", "商户消费", "网易严选", "香薰补充装", "支出", "129.00", "零钱", "支付成功"),
    ("{date} 21:06:09", "转账", "退款-美团", "订单退款", "收入", "48.00", "零钱", "已到账"),
    ("{date} 21:30:00", "商户消费", "瑞幸咖啡", "生椰拿铁", "支出", "16.00", "零钱", "支付成功"),
]


def sample_csv() -> str:
    today = date.today().strftime("%Y-%m-%d")
    output = io.StringIO()
    writer = csv.writer(output, lineterminator="\n")
    for row in SAMPLE_ROWS:
        writer.writerow([cell.format(date=today) if "{" in cell else cell for cell in row])
    return output.getvalue()
