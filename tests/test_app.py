"""后端关键路径测试：权限、去重、金额、语音多笔、导入与查账。

运行：
    python -m unittest discover -s tests -v
"""
from __future__ import annotations

import os
import tempfile
import unittest
from datetime import date
from pathlib import Path
from unittest.mock import patch

TMP_DIR = tempfile.TemporaryDirectory()
os.environ["HOMELEDGER_DB"] = str(Path(TMP_DIR.name) / "test.db")
os.environ["HOMELEDGER_DATA_DIR"] = TMP_DIR.name
os.environ["HOMELEDGER_AGENT_SCHEDULER"] = "0"

from fastapi.testclient import TestClient  # noqa: E402

from app.main import app  # noqa: E402
from app.services import agent as agent_service, llm as llm_service, llm_parser  # noqa: E402


class HomeLedgerTestCase(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.client_ctx = TestClient(app)
        cls.client = cls.client_ctx.__enter__()
        cls.token_a = cls.login("a")
        cls.token_b = cls.login("b")

    @classmethod
    def tearDownClass(cls):
        cls.client_ctx.__exit__(None, None, None)
        TMP_DIR.cleanup()

    @classmethod
    def login(cls, person: str) -> str:
        response = cls.client.post("/api/v1/auth/demo", json={"person": person})
        assert response.status_code == 200, response.text
        return response.json()["token"]

    def headers(self, token: str | None = None) -> dict:
        return {"Authorization": f"Bearer {token or self.token_a}"}

    def test_agent_monthly_review_and_memory(self):
        response = self.client.post(
            "/api/v1/agent/run",
            json={"goal": "帮我做本月财务复盘"},
            headers=self.headers(),
        )
        self.assertEqual(response.status_code, 200, response.text)
        body = response.json()
        self.assertEqual(body["intent"], "monthly_review")
        self.assertGreaterEqual(len(body["plan"]), 3)
        self.assertTrue(body["headline"])
        self.assertTrue(body["verification"])
        self.assertIn("只读", " ".join(body["verification"]))

        memory = self.client.post(
            "/api/v1/agent/memories",
            json={"content": "多关注餐饮"},
            headers=self.headers(),
        )
        self.assertEqual(memory.status_code, 200, memory.text)
        memory_id = memory.json()["memory"]["id"]
        body = self.client.post(
            "/api/v1/agent/run",
            json={"goal": "为什么这个月超支"},
            headers=self.headers(),
        ).json()
        self.assertEqual(body["intent"], "overspend_reason")
        self.assertIn("多关注餐饮", body["memory_used"])
        deleted = self.client.delete(f"/api/v1/agent/memories/{memory_id}", headers=self.headers())
        self.assertEqual(deleted.status_code, 200)

    def test_membership_brands_reason_and_learning(self):
        cases = [
            ("今天开通了喜马拉雅会员，花了25", "fun", "听书/听音频", "inferred"),
            ("腾讯视频会员30", "fun", "追剧/看视频", "inferred"),
            ("网易云音乐会员15", "fun", "听音乐", "inferred"),
            ("山姆会员店260", "shopping", "购物会员", "inferred"),
            ("百度网盘会员25", "digital", "备份文件", "inferred"),
            ("今天去吃海底捞，花了200", "food", "吃火锅/聚餐", "inferred"),
            ("为了追剧开通腾讯视频会员30", "fun", "追剧", "explicit"),
        ]
        for text, code, reason, source in cases:
            body = self.client.post(
                "/api/v1/transactions/voice-parse",
                json={"text": text},
                headers=self.headers(),
            ).json()
            draft = body["draft"]
            self.assertEqual(draft["category"]["code"], code, (text, draft))
            self.assertEqual(draft["note"], reason, (text, draft))
            self.assertEqual(draft["reason_source"], source, (text, draft))

        # 用户把「喜马拉雅」从娱乐改到教育后，语音应记住这个个人规则
        cats = {item["code"]: item for item in self.client.get("/api/v1/meta").json()["categories"]}
        created = self.client.post(
            "/api/v1/transactions",
            json={
                "amount_cents": 2000,
                "txn_date": date.today().isoformat(),
                "category_code": "fun",
                "merchant": "喜马拉雅",
                "item": "喜马拉雅会员",
                "client_txn_id": "brand-learn-1",
            },
            headers=self.headers(),
        )
        self.assertEqual(created.status_code, 200, created.text)
        txn_id = created.json()["transaction"]["id"]
        updated = self.client.patch(
            f"/api/v1/transactions/{txn_id}",
            json={"category_id": cats["education"]["id"]},
            headers=self.headers(),
        )
        self.assertEqual(updated.status_code, 200, updated.text)
        body = self.client.post(
            "/api/v1/transactions/voice-parse",
            json={"text": "喜马拉雅会员25"},
            headers=self.headers(),
        ).json()
        self.assertEqual(body["draft"]["category"]["code"], "education")

        # 语音草稿确认入账时，也应把最终分类学成个人商家规则
        created = self.client.post(
            "/api/v1/transactions",
            json={
                "amount_cents": 2000,
                "txn_date": date.today().isoformat(),
                "category_code": "food",
                "merchant": "老王面馆",
                "item": "牛肉面",
                "source": "voice",
                "client_txn_id": "brand-learn-2",
            },
            headers=self.headers(),
        )
        self.assertEqual(created.status_code, 200, created.text)
        body = self.client.post(
            "/api/v1/transactions/voice-parse",
            json={"text": "去老王面馆200"},
            headers=self.headers(),
        ).json()
        self.assertEqual(body["draft"]["category"]["code"], "food")

    def test_llm_primary_and_rules_fallback(self):
        llm_draft = {
            "action": "吃海底捞",
            "location": "海底捞",
            "amount": 200,
            "reason": "个人需求",
        }
        with patch.object(llm_parser.llm, "enabled", return_value=True), patch.object(
            llm_parser.llm, "chat_json", return_value=llm_draft
        ):
            body = self.client.post(
                "/api/v1/transactions/voice-parse",
                json={"text": "今天去吃海底捞，花了200"},
                headers=self.headers(),
            ).json()
        self.assertEqual(body["engine"], "llm", body)
        self.assertEqual(body["draft"]["amount_cents"], 20000)
        self.assertEqual(body["draft"]["category"]["code"], "food")
        self.assertEqual(body["extract"]["reason"], "个人需求")

        # 修改解析结果 -> 写 corrections -> 下一次 prompt 带最近纠正
        original = body["extract"]
        corrected = {**original, "reason": "社交邀请"}
        saved = self.client.post(
            "/api/v1/transactions/voice-corrections",
            json={
                "source_text": "今天去吃海底捞，花了200",
                "original": original,
                "corrected": corrected,
            },
            headers=self.headers(),
        )
        self.assertEqual(saved.status_code, 200, saved.text)
        self.assertTrue(saved.json()["saved"])
        captured = {}

        def fake_chat(system, user):
            captured["system"] = system
            captured["user"] = user
            return {**llm_draft, "reason": "个人需求"}

        with patch.object(llm_parser.llm, "enabled", return_value=True), patch.object(
            llm_parser.llm, "chat_json", side_effect=fake_chat
        ):
            body2 = self.client.post(
                "/api/v1/transactions/voice-parse",
                json={"text": "和朋友去吃海底捞，花了200"},
                headers=self.headers(),
            ).json()
        self.assertIn("当前时间戳", captured["user"])
        self.assertIn("最近纠正", captured["user"])
        # 原因由规则覆盖：句中有“朋友” -> 社交邀请
        self.assertEqual(body2["extract"]["reason"], "社交邀请")

        # 模型失败 -> legacy_parser，仍能产出草稿
        with patch.object(llm_parser.llm, "enabled", return_value=True), patch.object(
            llm_parser.llm, "chat_json", side_effect=llm_service.LLMError("invalid JSON")
        ):
            body = self.client.post(
                "/api/v1/transactions/voice-parse",
                json={"text": "今天去吃海底捞，花了200"},
                headers=self.headers(),
            ).json()
        self.assertEqual(body["engine"], "legacy", body)
        self.assertEqual(body["draft"]["category"]["code"], "food")
        self.assertIn("fallback_reason", body)

        with patch.object(agent_service.llm, "enabled", return_value=True), patch.object(
            agent_service.llm,
            "classify_agent_goal",
            return_value={"intent": "overspend_reason", "month": None, "focus_category": "餐饮", "confidence": 0.9},
        ):
            body = self.client.post(
                "/api/v1/agent/run",
                json={"goal": "帮我看看哪里花多了"},
                headers=self.headers(),
            ).json()
        self.assertEqual(body["engine"], "llm", body)
        self.assertEqual(body["intent"], "overspend_reason")
        self.assertEqual(body["plan"][0]["tool"], "llm_intent")

    def test_health(self):
        response = self.client.get("/api/health")
        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.json()["ok"])

    def test_demo_request_code_and_meta(self):
        meta = self.client.get("/api/v1/meta").json()
        self.assertTrue(meta["demo_mode"])
        self.assertEqual(meta["demo_code"], "123456")
        response = self.client.post("/api/v1/auth/request-code", json={"mobile": "13800138000"})
        self.assertEqual(response.status_code, 200, response.text)
        self.assertEqual(response.json()["demo_code"], "123456")

    def test_dashboard_and_budget(self):
        response = self.client.get("/api/v1/dashboard/summary", headers=self.headers())
        self.assertEqual(response.status_code, 200)
        data = response.json()
        self.assertGreater(data["totals"]["expense_cents"], 0)
        self.assertEqual(len(data["members"]), 2)
        self.assertEqual(data["month"], __import__("datetime").date.today().strftime("%Y-%m"))
        self.assertIn("budget", data)

    def test_privacy_partner_cannot_see_private_merchant(self):
        # A 的私密 M Stand 不能被 B 看到
        response = self.client.get("/api/v1/transactions", params={"q": "M Stand"}, headers=self.headers(self.token_b))
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["total"], 0)
        response = self.client.get("/api/v1/dashboard/summary", headers=self.headers(self.token_b))
        names = [item["name"] for item in response.json()["categories"]]
        self.assertIn("伴侣私密", names)
        self.assertNotIn("M Stand", str(response.json()))

    def test_partner_cannot_modify_other_transaction(self):
        # 找到 A 的一笔共享账目，用 B 修改
        response = self.client.get("/api/v1/transactions", params={"owner_id": 1, "limit": 1}, headers=self.headers())
        self.assertEqual(response.status_code, 200)
        items = response.json()["items"]
        self.assertTrue(items)
        txn_id = items[0]["id"]
        response = self.client.patch(f"/api/v1/transactions/{txn_id}", json={"item": "越权修改"}, headers=self.headers(self.token_b))
        self.assertEqual(response.status_code, 403)

    def test_manual_transaction_and_duplicate_guard(self):
        payload = {
            "amount_yuan": 19.9,
            "direction": "expense",
            "txn_date": __import__("datetime").date.today().isoformat(),
            "category_code": "food",
            "merchant": "测试专用咖啡店",
            "item": "测试拿铁",
            "source": "manual",
            "visible_to_partner": True,
            "client_txn_id": "test-idempotent-1",
        }
        first = self.client.post("/api/v1/transactions", json=payload, headers=self.headers())
        self.assertEqual(first.status_code, 200, first.text)
        txn_id = first.json()["transaction"]["id"]
        self.assertEqual(first.json()["transaction"]["amount_cents"], 1990)
        # client_txn_id 幂等
        second = self.client.post("/api/v1/transactions", json=payload, headers=self.headers())
        self.assertEqual(second.status_code, 200)
        self.assertEqual(second.json()["transaction"]["id"], txn_id)
        # 相同金额/日期/商家/账户再次提交会被去重拦截
        payload.pop("client_txn_id")
        third = self.client.post("/api/v1/transactions", json=payload, headers=self.headers())
        self.assertEqual(third.status_code, 409)
        self.assertEqual(third.json()["code"], "DUPLICATE_TXN")
        # 删除自己刚创建的账目
        deleted = self.client.delete(f"/api/v1/transactions/{txn_id}", headers=self.headers())
        self.assertEqual(deleted.status_code, 200)

    def test_voice_parse_draft_and_multi(self):
        # 口语长句：地点、商品、原因、中文金额都要准确拆出
        response = self.client.post(
            "/api/v1/transactions/voice-parse",
            json={"text": "今天口渴去便利店买了一瓶绿茶，花了三块"},
            headers=self.headers(),
        )
        self.assertEqual(response.status_code, 200)
        body = response.json()
        self.assertEqual(body["status"], "draft")
        self.assertEqual(body["draft"]["amount_cents"], 300)
        self.assertEqual(body["draft"]["merchant"], "便利店")
        self.assertEqual(body["draft"]["item"], "一瓶绿茶")
        self.assertEqual(body["draft"]["note"], "口渴")
        self.assertEqual(body["draft"]["category"]["code"], "shopping")

        response = self.client.post(
            "/api/v1/transactions/voice-parse",
            json={"text": "今天中午吃火锅花了168"},
            headers=self.headers(),
        )
        self.assertEqual(response.status_code, 200)
        body = response.json()
        self.assertEqual(body["status"], "draft")
        self.assertEqual(body["draft"]["amount_cents"], 16800)
        self.assertEqual(body["draft"]["category"]["code"], "food")

        response = self.client.post(
            "/api/v1/transactions/voice-parse",
            json={"text": "早上咖啡28，晚上打车35"},
            headers=self.headers(),
        )
        body = response.json()
        self.assertEqual(body["status"], "need_clarify", body)
        self.assertGreaterEqual(len(body["candidates"]), 2)

        response = self.client.post(
            "/api/v1/transactions/voice-parse",
            json={"text": "买了点水果"},
            headers=self.headers(),
        )
        self.assertIn("amount", response.json()["missing"])

    def test_voice_breaks_down_breakfast_and_completes_sentence(self):
        response = self.client.post(
            "/api/v1/transactions/voice-parse",
            json={"text": "早上买了一笼包子5块钱"},
            headers=self.headers(),
        )
        self.assertEqual(response.status_code, 200)
        body = response.json()
        self.assertEqual(body["status"], "draft")
        self.assertEqual(body["draft"]["amount_cents"], 500)
        self.assertEqual(body["draft"]["item"], "一笼包子")
        self.assertEqual(body["draft"]["category"]["code"], "food")
        self.assertEqual(body["draft"]["txn_time"], "08:00")
        self.assertIn("一笼包子", body["draft"]["complete_sentence"])
        self.assertIn("餐饮", body["draft"]["complete_sentence"])

        # 缺动词、缺主语的短句也要补成完整结构
        response = self.client.post(
            "/api/v1/transactions/voice-parse",
            json={"text": "包子5块"},
            headers=self.headers(),
        )
        body = response.json()
        self.assertEqual(body["draft"]["category"]["code"], "food")
        self.assertEqual(body["draft"]["item"], "包子")
        self.assertIn("买了包子", body["draft"]["complete_sentence"])
        self.assertEqual(body["draft"]["purpose"], "包子")
        self.assertEqual(body["draft"]["expense_type"]["name"], "餐饮")

        response = self.client.post(
            "/api/v1/transactions/voice-parse",
            json={"text": "今天买烤串三十"},
            headers=self.headers(),
        )
        draft = response.json()["draft"]
        self.assertEqual(draft["amount_cents"], 3000)
        self.assertEqual(draft["item"], "烤串")
        self.assertEqual(draft["purpose"], "烤串")
        self.assertEqual(draft["expense_type"]["name"], "餐饮")
        self.assertEqual(draft["category"]["code"], "food")
        self.assertEqual(draft["complete_sentence"], "今天，你买了烤串，花了 ¥30.00，费用类型为餐饮。")

        # 中文数字后没有「元/块」也要识别成金额
        for text in ("今天买咖啡花了三十", "今天买咖啡花30"):
            response = self.client.post(
                "/api/v1/transactions/voice-parse",
                json={"text": text},
                headers=self.headers(),
            )
            body = response.json()
            self.assertEqual(body["draft"]["amount_cents"], 3000, (text, body))
            self.assertEqual(body["draft"]["item"], "咖啡", (text, body))
            self.assertIn("咖啡", body["draft"]["complete_sentence"])

        # 只有金额、没有用途和类型时，不能静默归到「其他」
        response = self.client.post(
            "/api/v1/transactions/voice-parse",
            json={"text": "今天花了30"},
            headers=self.headers(),
        )
        body = response.json()
        self.assertIn("purpose", body["missing"])
        self.assertIn("expense_type", body["missing"])
        self.assertIsNone(body["draft"]["expense_type"])

        # 「人均」后面可以是不带元/块的金额，用途从活动本身提取
        response = self.client.post(
            "/api/v1/transactions/voice-parse",
            json={"text": "今天去露营，人均五十"},
            headers=self.headers(),
        )
        draft = response.json()["draft"]
        self.assertEqual(draft["amount_cents"], 5000)
        self.assertEqual(draft["purpose"], "露营")
        self.assertEqual(draft["expense_type"]["name"], "娱乐")
        self.assertEqual(draft["complete_sentence"], "今天，你去露营，花了 ¥50.00，费用类型为娱乐。")

    def test_query_is_deterministic_and_scoped(self):
        response = self.client.post("/api/v1/query/ask", json={"text": "这个月外卖一共多少"}, headers=self.headers())
        self.assertEqual(response.status_code, 200)
        body = response.json()
        self.assertEqual(body["intent"], "category_amount")
        transactions = self.client.get(
            "/api/v1/transactions",
            params={"direction": "expense", "limit": 200, "month": __import__("datetime").date.today().strftime("%Y-%m")},
            headers=self.headers(),
        ).json()["items"]
        expected = sum(item["amount_cents"] for item in transactions if item["category"]["code"] == "food")
        self.assertEqual(body["amount_cents"], expected)
        self.assertIn("私密", body["scope_note"] or "")

    def test_import_sample_confirm(self):
        response = self.client.post("/api/v1/imports/sample", headers=self.headers())
        self.assertEqual(response.status_code, 200, response.text)
        batch = response.json()
        self.assertGreaterEqual(len(batch["items"]), 5)
        self.assertTrue(any(item["direction"] == "income" for item in batch["items"]))
        checked = [item["id"] for item in batch["items"] if item["status"] != "duplicate"]
        result = self.client.post(
            f"/api/v1/imports/{batch['batch_id']}/confirm",
            json={"item_ids": checked, "edits": []},
            headers=self.headers(),
        )
        self.assertEqual(result.status_code, 200, result.text)
        self.assertGreater(result.json()["inserted"], 0)

    def test_import_real_wechat_csv_and_zip(self):
        import io
        import zipfile

        content = """微信支付账单明细,,,,,,,,,,
微信昵称：[测试],,,,,,,,,,
起始时间：[2026-01-01 00:00:00] 终止时间：[2026-03-31 23:59:59],,,,,,,,,,
导出时间：[2026-04-01 10:00:00],,,,,,,,,,
共2笔记录,,,,,,,,,,
收入：1笔 20.00元,,,,,,,,,,
支出：1笔 3.00元,,,,,,,,,,
----------------------微信支付账单明细列表--------------------,,,,,,,,,,
交易时间,交易类型,交易对方,商品,收/支,金额(元),支付方式,当前状态,交易单号,商户单号,备注
2026-03-01 12:00:00,商户消费,便利店,绿茶,支出,¥3.00,零钱,支付成功,1001,2001,
2026-03-02 09:00:00,转账,张三,退款,收入,¥20.00,零钱,已到账,1002,2002,
"""
        encoded = content.encode("utf-8-sig")
        response = self.client.post(
            "/api/v1/imports/upload",
            files={"file": ("微信支付账单(20260101-20260331).csv", encoded, "text/csv")},
            headers=self.headers(),
        )
        self.assertEqual(response.status_code, 200, response.text)
        batch = response.json()
        self.assertEqual(len(batch["items"]), 2, batch)
        self.assertEqual(batch["source"], "wechat")
        self.assertEqual({item["direction"] for item in batch["items"]}, {"expense", "income"})
        self.assertTrue(any(item["merchant"] == "便利店" for item in batch["items"]))

        # ZIP 内包含同一份 CSV，也应自动解包
        buffer = io.BytesIO()
        with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as archive:
            archive.writestr("微信支付账单/微信支付账单.csv", encoded)
        response = self.client.post(
            "/api/v1/imports/upload",
            files={"file": ("微信账单.zip", buffer.getvalue(), "application/zip")},
            headers=self.headers(),
        )
        self.assertEqual(response.status_code, 200, response.text)
        self.assertEqual(len(response.json()["items"]), 2, response.json())

    def test_import_same_amount_same_day_distinct_ids(self):
        content = """微信支付账单明细,,,,
,,,,,,
交易时间,交易对方,商品,收/支,金额(元),支付方式,当前状态,交易单号
2026-10-20 12:00:00,同额测试便利店,矿泉水,支出,3.00,零钱,支付成功,TXN-A
2026-10-20 18:00:00,同额测试便利店,矿泉水,支出,3.00,零钱,支付成功,TXN-B
"""
        response = self.client.post(
            "/api/v1/imports/upload",
            files={"file": ("微信测试.csv", content.encode("utf-8-sig"), "text/csv")},
            headers=self.headers(),
        )
        self.assertEqual(response.status_code, 200, response.text)
        batch = response.json()
        self.assertEqual(len(batch["items"]), 2, batch)
        self.assertEqual({item["status"] for item in batch["items"]}, {"pending"})

    def test_import_helpers_excel_and_external_id(self):
        from datetime import date

        from app.services.importer import _excel_serial_datetime
        from app.services.text import dedup_hash

        parsed = _excel_serial_datetime("46321.82608796296")
        self.assertIsNotNone(parsed)
        self.assertEqual(parsed.date(), date(2026, 10, 26))
        self.assertEqual(parsed.hour, 19)
        # 同一商家同一天两笔同金额交易，用微信交易单号区分，不能互相吞掉
        first = dedup_hash(1, 300, "2026-10-26", "便利店", "零钱", "expense", "txn-001")
        second = dedup_hash(1, 300, "2026-10-26", "便利店", "零钱", "expense", "txn-002")
        self.assertNotEqual(first, second)

    def test_first_month_vip_gets_alert(self):
        from datetime import date

        response = self.client.post(
            "/api/v1/transactions",
            json={
                "amount_yuan": 25.0,
                "direction": "expense",
                "txn_date": date.today().isoformat(),
                "category_code": "fun",
                "merchant": "优酷",
                "item": "首月会员",
                "visible_to_partner": True,
                "source": "manual",
            },
            headers=self.headers(),
        )
        self.assertEqual(response.status_code, 200, response.text)
        subscriptions = self.client.get("/api/v1/subscriptions", headers=self.headers()).json()["items"]
        target = next((item for item in subscriptions if item["merchant"] == "优酷"), None)
        self.assertIsNotNone(target, subscriptions)
        self.assertEqual(target["source"], "first_charge")
        reminders = self.client.get("/api/v1/reminders?status=all", headers=self.headers()).json()["items"]
        first_alert = next((item for item in reminders if item["title"].startswith("「优酷」")), None)
        self.assertIsNotNone(first_alert, reminders)
        self.assertIn("预计", first_alert["body"])
        # 重复扫描不应重复生成首月提醒
        self.client.post("/api/v1/reminders/scan", headers=self.headers())
        self.client.post("/api/v1/reminders/scan", headers=self.headers())
        reminders = self.client.get("/api/v1/reminders?status=all", headers=self.headers()).json()["items"]
        same = [item for item in reminders if item["title"].startswith("「优酷」")]
        self.assertEqual(len(same), 1)

    def test_import_single_vip_triggers_alert(self):
        import datetime as datetime_module

        charge_date = datetime_module.date.today() - datetime_module.timedelta(days=6)
        content = f"""支付宝交易记录明细查询
账号:[test@example.com]
起始日期:[2026-09-01 00:00:00]    终止日期:[2026-10-27 00:00:00]
---------------------------------交易记录明细列表------------------------------------
交易时间,交易分类,交易对方,对方账号,商品说明,收/支,金额,交易状态,交易订单号,商家订单号,备注
{charge_date.isoformat()} 12:00:00,充值缴费,芒果TV,member@example.com,连续包月会员,支出,25.00,交易成功,TXN-MANGO-1,ORDER-1,
"""
        encoded = content.encode("utf-8-sig")
        response = self.client.post(
            "/api/v1/imports/upload",
            files={"file": ("支付宝账单.csv", encoded, "text/csv")},
            headers=self.headers(),
        )
        self.assertEqual(response.status_code, 200, response.text)
        batch = response.json()
        self.assertEqual(len(batch["items"]), 1, batch)
        checked = [item["id"] for item in batch["items"]]
        result = self.client.post(
            f"/api/v1/imports/{batch['batch_id']}/confirm",
            json={"item_ids": checked, "edits": []},
            headers=self.headers(),
        )
        self.assertEqual(result.status_code, 200, result.text)
        self.assertGreaterEqual(result.json().get("reminders_created", {}).get("first_month", 0), 1, result.json())
        reminders = self.client.get("/api/v1/reminders?status=all", headers=self.headers()).json()["items"]
        self.assertTrue(any(item["title"].startswith("「芒果TV」") for item in reminders), reminders)

    def test_subscription_detects_across_channels_and_price_change(self):
        from datetime import date

        today = date.today()
        current_date = today.replace(day=15)
        first_of_month = today.replace(day=1)
        previous_date = (first_of_month - __import__("datetime").timedelta(days=1)).replace(day=15)

        # 模拟首月微信、次月支付宝续费；商户名与金额都略有差异
        for day, merchant, amount, account_id in (
            (previous_date, "爱奇艺", 25.0, 1),
            (current_date, "爱奇艺VIP", 28.0, 2),
        ):
            response = self.client.post(
                "/api/v1/transactions",
                json={
                    "amount_yuan": amount,
                    "direction": "expense",
                    "txn_date": day.isoformat(),
                    "category_code": "fun",
                    "merchant": merchant,
                    "item": "视频会员",
                    "account_id": account_id,
                    "visible_to_partner": True,
                    "source": "import",
                },
                headers=self.headers(),
            )
            self.assertEqual(response.status_code, 200, response.text)

        response = self.client.post("/api/v1/reminders/scan", headers=self.headers())
        self.assertEqual(response.status_code, 200, response.text)
        subscriptions = self.client.get("/api/v1/subscriptions", headers=self.headers()).json()["items"]
        iqiyi = next((item for item in subscriptions if item["merchant"] == "爱奇艺"), None)
        self.assertIsNotNone(iqiyi, subscriptions)
        self.assertEqual(iqiyi["amount_cents"], 2800)
        self.assertEqual(iqiyi["status"], "candidate")

    def test_budget_put_and_reminder(self):
        cats = self.client.get("/api/v1/meta").json()["categories"]
        food = next(item for item in cats if item["code"] == "food")
        response = self.client.put(
            "/api/v1/budgets",
            json={"month": __import__("datetime").date.today().strftime("%Y-%m"), "total_cents": 2_000_000, "categories": [{"category_id": food["id"], "amount_cents": 200_000}]},
            headers=self.headers(),
        )
        self.assertEqual(response.status_code, 200, response.text)
        self.assertEqual(response.json()["total_cents"], 2_000_000)

    def test_new_family_invite_join(self):
        # 新用户 A 创建家庭
        response = self.client.post("/api/v1/auth/login", json={"mobile": "13712345678", "code": "123456", "name": "测试用户"})
        self.assertEqual(response.status_code, 200, response.text)
        token_new = response.json()["token"]
        response = self.client.post("/api/v1/families", json={"name": "测试之家", "default_visibility": "smart"}, headers=self.headers(token_new))
        self.assertEqual(response.status_code, 200)
        invite = self.client.post("/api/v1/families/invite", headers=self.headers(token_new)).json()
        # 新用户 B 使用邀请码加入
        response = self.client.post("/api/v1/auth/login", json={"mobile": "13612345678", "code": "123456"})
        token_join = response.json()["token"]
        response = self.client.post("/api/v1/families/join", json={"token": invite["token"], "default_visibility": "smart"}, headers=self.headers(token_join))
        self.assertEqual(response.status_code, 200, response.text)
        self.assertEqual(len(response.json()["members"]), 2)
        # 第三人无法加入已满家庭（用新生成的有效邀请码）
        invite_full = self.client.post("/api/v1/families/invite", headers=self.headers(token_join)).json()
        response = self.client.post("/api/v1/auth/login", json={"mobile": "13512345678", "code": "123456"})
        token_third = response.json()["token"]
        response = self.client.post("/api/v1/families/join", json={"token": invite_full["token"]}, headers=self.headers(token_third))
        self.assertEqual(response.status_code, 409)


if __name__ == "__main__":
    unittest.main()
