import hashlib
import json
import os
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
from unittest.mock import AsyncMock, patch
from uuid import uuid4

import httpx
import fitz
from qdrant_client import QdrantClient
from sqlalchemy import create_engine

os.environ.setdefault("OPENAI_API_KEY", "fake-test-key")
os.environ.setdefault("UPLOAD_DIR", "data/test_uploads")
os.environ.setdefault("MINERU_OUTPUT_DIR", "data/test_parsed")

from app.api import databases, douyin, inventory
from app.api.auth import current_user
from app.main import app
from app.services import library, support
from app.services.mineru_service import MinerUService
from app.services.rag_service import RAGService, embedding_service


class SupportChannelsTest(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.directory = self.enterContext(TemporaryDirectory())
        self.enterContext(patch.multiple(
            douyin, CLIENT_KEY="app", CLIENT_SECRET="secret", ACCOUNT_ID="business",
            ACCESS_TOKEN="fake", REPLY_MODE="preview",
            QUEUE_PATH=Path(self.directory) / "inbox.sqlite",
        ))
        self.enterContext(patch.multiple(
            support, FAQ_PATH="", HUMAN_REPLY="请联系门店人工客服。",
        ))
        self.enterContext(patch.object(library, "LIBRARY_PATH", Path(self.directory) / "library.sqlite"))
        douyin.prepare_queue()
        self.addCleanup(app.dependency_overrides.clear)
        self.client = await self.enterAsyncContext(httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app), base_url="http://test",
        ))
        self.search = self.enterContext(patch.object(support.rag_service, "search", new_callable=AsyncMock))
        self.search.return_value = [{"doc": "营业指南", "page": 1, "score": 0.82, "text": "营业时间为每日 10:00 至 19:00。"}]
        self.model = self.enterContext(patch.object(
            support.llm_service.client.chat.completions, "create", new_callable=AsyncMock,
        ))
        self.model.return_value = SimpleNamespace(choices=[
            SimpleNamespace(message=SimpleNamespace(content="营业时间为每日 10:00 至 19:00。")),
        ])
        self.webhook = "/api/v1/channels/douyin/webhook"
        self.inbox = "/api/v1/channels/douyin/messages"

    async def callback(self, message_id="event-1", *, sender="customer", signed=True, recipient="business", message_type="text"):
        event = {
            "event": "receive_msg", "client_key": "app", "to_user_id": recipient,
            "from_user_id": sender, "content": {"message_type": message_type, "text": "什么时候营业？"},
        }
        body = json.dumps(event, ensure_ascii=False).encode()
        signature = hashlib.sha1(b"secret" + body).hexdigest() if signed else "invalid"
        return await self.client.post(self.webhook, content=body, headers={
            "Msg-Id": message_id, "X-Douyin-Signature": signature,
        })

    async def test_web_and_preview_webhook_share_grounded_answer(self):
        verify = await self.client.post(self.webhook, json={
            "client_key": "app", "event": "verify_webhook", "content": {"challenge": 123},
        })
        self.assertEqual(verify.json(), {"challenge": 123})
        self.assertEqual((await self.callback(signed=False)).status_code, 403)
        self.assertEqual((await self.callback(recipient="other")).status_code, 200)
        self.assertEqual((await self.callback(message_type="emoji")).status_code, 200)
        self.assertEqual((await self.callback()).status_code, 200)
        self.assertEqual((await self.callback()).status_code, 200)
        self.model.assert_not_called()  # The webhook acknowledges before any model work.
        with patch.object(douyin, "send_text", new_callable=AsyncMock) as send:
            self.assertTrue(await douyin.process_next(None))
            self.assertFalse(await douyin.process_next(None))
            send.assert_not_called()
        self.assertEqual((await self.client.get(self.inbox)).status_code, 401)
        app.dependency_overrides[current_user] = lambda: {"id": "staff", "is_admin": False}
        self.assertEqual((await self.client.get(self.inbox)).status_code, 403)
        app.dependency_overrides[current_user] = lambda: {"id": "staff", "is_admin": True}
        messages = (await self.client.get(self.inbox)).json()["messages"]
        self.assertEqual(len(messages), 1)
        self.assertEqual(messages[0]["status"], "preview")
        reply = await self.client.post("/api/v1/rag/chat", json={"query": "什么时候营业？"})
        self.assertEqual(reply.status_code, 200)
        self.assertEqual(reply.json()["answer"], messages[0]["reply"])
        self.assertEqual(reply.json()["results"][0]["doc"], "营业指南")
        human = await self.client.post("/api/v1/rag/chat", json={"query": "联系人工客服"})
        self.assertTrue(human.json()["handoff"])
        self.assertEqual(human.json()["answer"], "请联系门店人工客服。")

    async def test_live_send_and_timeout_do_not_retry_duplicate_callbacks(self):
        douyin.REPLY_MODE = "live"
        requests = []

        def mock_douyin(request):
            requests.append(request)
            if len(requests) == 2:
                raise httpx.ReadTimeout("simulated timeout", request=request)
            return httpx.Response(200, json={"data": {"error_code": 0}})

        async with httpx.AsyncClient(transport=httpx.MockTransport(mock_douyin)) as outbound:
            for event in ("sent", "timed-out"):
                self.assertEqual((await self.callback(event)).status_code, 200)
                self.assertTrue(await douyin.process_next(outbound))
                self.assertEqual((await self.callback(event)).status_code, 200)
                self.assertFalse(await douyin.process_next(outbound))
        self.assertEqual(len(requests), 2)
        self.assertEqual(requests[0].url.params["open_id"], "business")
        self.assertEqual(requests[0].headers["access-token"], "fake")
        sent = json.loads(requests[0].content)
        self.assertEqual(sent["to_user_id"], "customer")
        self.assertIn("19:00", json.loads(sent["content"])["text"])
        history = self.model.call_args.kwargs["messages"]
        self.assertEqual([item["role"] for item in history], ["system", "user", "assistant", "user"])
        app.dependency_overrides[current_user] = lambda: {"is_admin": True}
        records = (await self.client.get(self.inbox)).json()["messages"]
        self.assertEqual([row["status"] for row in records], ["failed", "sent"])

    async def test_faq_and_missing_knowledge(self):
        faq = Path(self.directory) / "faq.md"
        faq.write_text("每天 10:00 至 19:00 营业。", encoding="utf-8")
        with patch.object(support, "FAQ_PATH", str(faq)):
            answer, _, handoff = await support.answer_customer("几点营业？")
            self.search.assert_not_called()
            self.assertIn("19:00", answer)
            self.assertFalse(handoff)
            self.assertIn("10:00", self.model.call_args.kwargs["messages"][-1]["content"])
        self.search.return_value = []
        answer, sources, handoff = await support.answer_customer("我要查询订单进度")
        self.assertIn("人工客服", answer)
        self.assertEqual(sources, [])
        self.assertTrue(handoff)

    async def test_pdf_text_fallback_can_be_indexed_and_retrieved(self):
        pdf = Path(self.directory) / "customer_guide.pdf"
        with fitz.open() as doc:
            doc.new_page().insert_text((50, 50), "The store opens every day at 10:00 and closes at 19:00.")
            doc.save(pdf)
        with patch.dict(os.environ, {"MINERU_OUTPUT_DIR": str(Path(self.directory) / "parsed")}):
            with patch("app.services.mineru_service.shutil.which", return_value=None):
                parsed = await MinerUService().parse_pdf(str(pdf))
        self.assertEqual(parsed["status"], "success")
        service = RAGService()
        service.client = QdrantClient(":memory:")
        vector = [1.0] + [0.0] * 3071
        with patch.object(embedding_service, "embed_text", AsyncMock(return_value=vector)):
            with patch.object(embedding_service, "embed_query", AsyncMock(return_value=vector)):
                chunks = await service.index_document(pdf.stem, {
                    "pages": [{"page_num": 1, "text_blocks": [{"content": parsed["content_list"][0]["text"]}]}],
                }, {})
                results = await service.search("When does the store open?")
        self.assertEqual(chunks, 1)
        self.assertIn("10:00", results[0]["text"])

    async def test_imported_notes_are_scoped_between_chat_and_live(self):
        self.search.return_value = []
        app.dependency_overrides[current_user] = lambda: {"is_admin": False}
        endpoint = "/api/v1/library/import"
        notes = json.dumps([{"title": "周末话术", "content": "直播时用‘各位观众’称呼。"}], ensure_ascii=False).encode()
        self.assertEqual((await self.client.post(endpoint, files={"file": ("notes.json", notes)},
                                                data={"kind": "memory", "scope": "live"})).status_code, 403)
        self.assertEqual((await self.client.post("/api/v1/live/draft", json={"question": "几点营业？"})).status_code, 403)
        app.dependency_overrides[current_user] = lambda: {"is_admin": True}

        async def upload(name, content, kind, scope):
            return await self.client.post(endpoint, files={"file": (name, content)}, data={"kind": kind, "scope": scope})

        self.assertEqual((await upload("notes.json", notes, "memory", "live")).json()["imported"], 1)
        self.assertEqual((await upload("notes.json", notes, "memory", "live")).json()["duplicates"], 1)
        invalid = [{"title": "先不保存", "content": "有效"}, {"title": "缺失正文"}]
        self.assertEqual((await upload("bad.json", json.dumps(invalid).encode(), "knowledge", "shared")).status_code, 422)
        memory_only = (await self.client.post("/api/v1/live/draft", json={"question": "几点营业？"})).json()
        self.assertTrue(memory_only["handoff"])
        self.model.assert_not_called()

        await upload("营业信息.txt", "每天 10:00 至 19:00 营业。".encode(), "knowledge", "shared")
        await upload("直播活动.md", "直播有品牌知识介绍环节。".encode(), "knowledge", "live")
        chat = await self.client.post("/api/v1/rag/chat", json={"query": "几点营业？"})
        self.assertEqual(chat.json()["results"], [{"doc": "营业信息", "page": 0, "type": "text"}])
        self.assertNotIn("各位观众", self.model.call_args.kwargs["messages"][-1]["content"])
        live = await self.client.post("/api/v1/live/draft", json={"question": "几点营业？"})
        self.assertEqual(len(live.json()["sources"]), 2)
        self.assertIn("各位观众", self.model.call_args.kwargs["messages"][-1]["content"])
        entries = (await self.client.get("/api/v1/library")).json()["entries"]
        self.assertEqual(len(entries), 3)
        note_id = next(item["id"] for item in entries if item["kind"] == "memory")
        self.assertEqual((await self.client.delete(f"/api/v1/library/{note_id}")).status_code, 200)
        self.assertEqual(len((await self.client.get("/api/v1/library")).json()["entries"]), 2)

    async def test_database_management_checks_each_store_without_creating_files(self):
        endpoint = "/api/v1/admin/databases"
        app.dependency_overrides[current_user] = lambda: {"is_admin": False}
        self.assertEqual((await self.client.get(endpoint)).status_code, 403)
        app.dependency_overrides[current_user] = lambda: {"is_admin": True}
        with patch.object(databases, "postgres_overview", return_value={"status": "unavailable", "tables": []}):
            with patch.object(databases.rag_service, "get_stats", return_value={"collection": "support_knowledge", "status": "exists"}):
                report = (await self.client.get(endpoint)).json()
                self.assertEqual(report["library"], {"status": "empty", "counts": {}})
                self.assertFalse(library.LIBRARY_PATH.exists())
                library.import_entries("使用说明.txt", "测试知识。".encode(), "knowledge", "shared")
                report = (await self.client.get(endpoint)).json()
        self.assertEqual(report["postgres"]["status"], "unavailable")
        self.assertEqual(report["qdrant"]["collection"], "support_knowledge")
        self.assertEqual(report["library"]["counts"], {"knowledge": 1})
        self.assertEqual(report["douyin"], {"status": "ready", "counts": {}})

    async def test_inventory_documents_are_atomic_and_idempotent(self):
        local_engine = create_engine(f"sqlite:///{Path(self.directory) / 'inventory.sqlite'}")
        self.addCleanup(local_engine.dispose)
        self.enterContext(patch.object(inventory, "engine", return_value=local_engine))
        inventory.ensure_tables()
        prefix = "/api/v1/inventory"
        app.dependency_overrides[current_user] = lambda: {"is_admin": False}
        self.assertEqual((await self.client.get(f"{prefix}/products")).status_code, 403)
        app.dependency_overrides[current_user] = lambda: {"is_admin": True, "username": "试用管理员"}

        created = []
        for sku in ("filter", "oil"):
            reply = await self.client.post(f"{prefix}/products", json={
                "sku": sku, "name": sku, "unit": "件", "min_stock": 2,
            })
            self.assertEqual(reply.status_code, 201)
            created.append(reply.json())
        self.assertEqual((await self.client.post(f"{prefix}/products", json={
            "sku": "FILTER", "name": "duplicate", "unit": "件",
        })).status_code, 409)
        first, second = sorted(created, key=lambda product: product["id"])

        async def balances():
            items = (await self.client.get(f"{prefix}/products")).json()["products"]
            return {item["id"]: item["stock"] for item in items}

        inward = {
            "id": str(uuid4()), "kind": "inbound", "reason": "采购入库", "reference": "PO-001",
            "lines": [{"product_id": first["id"], "quantity": 6}, {"product_id": second["id"], "quantity": 2}],
        }
        for _ in range(2):
            self.assertEqual((await self.client.post(f"{prefix}/orders", json=inward)).status_code, 201)
        before = {first["id"]: 6, second["id"]: 2}
        self.assertEqual(await balances(), before)

        outward = {
            "id": str(uuid4()), "kind": "outbound", "reason": "领用出库",
            "lines": [{"product_id": first["id"], "quantity": 1}, {"product_id": second["id"], "quantity": 3}],
        }
        self.assertEqual((await self.client.post(f"{prefix}/orders", json=outward)).status_code, 409)
        self.assertEqual(await balances(), before)
        outward["lines"][1]["quantity"] = 2
        self.assertEqual((await self.client.post(f"{prefix}/orders", json=outward)).status_code, 201)
        self.assertEqual(await balances(), {first["id"]: 5, second["id"]: 0})

        count = {
            "id": str(uuid4()), "kind": "count", "reason": "实物盘点",
            "lines": [{"product_id": first["id"], "quantity": 4, "expected_stock": 6}],
        }
        self.assertEqual((await self.client.post(f"{prefix}/orders", json=count)).status_code, 409)
        count["lines"][0]["expected_stock"] = 5
        self.assertEqual((await self.client.post(f"{prefix}/orders", json=count)).status_code, 201)
        self.assertEqual(await balances(), {first["id"]: 4, second["id"]: 0})

        ledger = (await self.client.get(f"{prefix}/orders")).json()["orders"]
        self.assertEqual([order["kind"] for order in ledger], ["count", "outbound", "inbound"])
        self.assertEqual(ledger[0]["lines"][0]["delta"], -1)
        self.assertEqual(ledger[0]["lines"][0]["stock_after"], 4)
        self.assertEqual(ledger[2]["reference"], "PO-001")


if __name__ == "__main__":
    unittest.main()
