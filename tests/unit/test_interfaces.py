"""API·화면·평가 도구가 같은 서비스를 사용하며 실패를 안전하게 처리하는지 검증한다."""
from copy import deepcopy
import csv
from dataclasses import asdict, replace
from io import StringIO
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import Mock, patch

from fastapi.testclient import TestClient
from app_fixtures import ITEM, runtime
from extensions.api.main import create_app
from scripts.collect_documents import run as collect
from scripts.evaluate_rag import evaluate
from src.collectors.local_files import load_document_bundle
from src.collectors.registry import record_sources
from src.collectors.wikipedia import WikipediaCollector
from src.models import ChatResponse, SourceDocument, SourceRef
from src.source_utils import source_location
from src.ui.session import append_turn, clear_history, get_history


class InterfaceTests(unittest.TestCase):
    def setUp(self):
        temporary = TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.path = Path(temporary.name)

    def test_api_chat_feature_and_discovery_use_real_services(self):
        context = runtime(self.path, [
            "간접광을 좋아합니다. [근거 1]", "관리 가이드입니다. [근거 1]",
            '{"item_ids":["plant-1"],"constraints":[{"field":"light","operator":"eq","value":"간접광"}]}',
        ])
        with TestClient(create_app(context)) as client:
            self.assertEqual(client.get("/health").json(), {"status": "ok"})
            self.assertEqual(client.get("/items").json()["items"][0]["item_id"], ITEM.item_id)
            response = client.post("/chat", json={"item_id": ITEM.item_id, "question": "빛은?"})
            self.assertEqual(response.status_code, 200, response.text)
            self.assertEqual([e["number"] for e in response.json()["cited_evidence"]], [1])
            self.assertIn("text", response.json()["cited_evidence"][0])
            response = client.post("/feature", json={"item_id": ITEM.item_id, "request": "창가 관리"})
            self.assertEqual(response.status_code, 200, response.text)
            self.assertTrue(response.json()["cited_evidence"])
            response = client.post("/discover", json={"conditions": "간접광"})
            self.assertEqual(response.status_code, 200, response.text)
            self.assertEqual(response.json()["items"][0]["item_id"], ITEM.item_id)

    def test_api_rejects_invalid_inputs_and_hides_internal_errors(self):
        context = runtime(self.path)
        context.model.invoke.side_effect = RuntimeError("do-not-expose-secret")
        with TestClient(create_app(context)) as client:
            response = client.post("/chat", json={"item_id": ITEM.item_id, "question": "질문",
                                                 "history": [{"role": "system", "content": "do-not-expose-secret"}]})
            self.assertEqual(response.status_code, 422)
            self.assertNotIn("do-not-expose-secret", response.text)
            self.assertEqual(client.post("/chat", json={"item_id": "missing", "question": "질문"}).status_code, 404)
            response = client.post("/chat", json={"item_id": ITEM.item_id, "question": "질문"})
            self.assertEqual(response.status_code, 503)
            self.assertNotIn("do-not-expose-secret", response.text)
            self.assertNotIn("Traceback", response.text)

    def test_api_preparation_is_idempotent_and_frontend_is_served(self):
        context = runtime(self.path)
        with TestClient(create_app(context)) as client:
            for _ in range(2):
                self.assertEqual(client.post("/prepare").json()["indexed_items"], 1)
            self.assertEqual(len(context.stores[0].get()["ids"]), 1)
            self.assertIn("식물 지식 도우미", client.get("/").text)
            self.assertEqual(client.get("/static/app.js").status_code, 200)
            self.assertEqual(client.get("/static/styles.css").status_code, 200)
        context.model.invoke.assert_not_called()

    def test_source_links_remove_credentials_and_local_parent_directories(self):
        self.assertEqual(source_location("https://example.org/doc?API_KEY=private&page=2"),
                         "https://example.org/doc?page=2")
        for value in ("file:///C:/private/folder/plant.pdf", r"C:\private\folder\plant.pdf",
                      "https://user:private@example.org/plant.pdf"):
            with self.subTest(value=value):
                self.assertEqual(source_location(value), "plant.pdf")

    def test_sessions_keep_item_and_user_histories_separate(self):
        first, second = {}, {}
        append_turn(first, "plant-1", "질문", ChatResponse("답변", [], []))
        append_turn(first, "plant-2", "다른 질문", ChatResponse("다른 답변", [], []))
        self.assertEqual(get_history(second, "plant-1"), [])
        clear_history(first, "plant-1")
        self.assertEqual(get_history(first, "plant-1"), [])
        self.assertEqual(len(get_history(first, "plant-2")), 2)

    def test_wikipedia_preserves_redirected_primary_and_strips_snippet_html(self):
        client = Mock()
        client.get_json.side_effect = [
            {"query": {"pages": [{"pageid": 12, "title": "스킨답서스"}]}},
            {"query": {"search": [{"pageid": 12, "title": "스킨답서스", "snippet": "<b>중복</b>"},
                                  {"pageid": 13, "title": "식물", "snippet": "<b>잎</b> &amp; 줄기"}]}},
            {"query": {"pages": [{"pageid": 12, "title": "스킨답서스", "extract": "식물 본문입니다."}]}},
        ]
        collector = WikipediaCollector(client)
        candidates = collector.search("별칭", ITEM.item_id)
        self.assertEqual(len(candidates), 2)
        self.assertTrue(candidates[0].is_primary)
        self.assertEqual(candidates[1].summary, "잎 & 줄기")
        document = collector.fetch(candidates[0], ITEM.item_id, "별칭")
        self.assertEqual(document.document_id, "wikipedia:ko:12")
        self.assertEqual(document.source.uri, "https://ko.wikipedia.org/w/index.php?curid=12")
        self.assertEqual(document.item_id, ITEM.item_id)
        self.assertTrue(document.collected_at)

    def test_exported_multi_page_bundle_keeps_pages_and_rejects_duplicates(self):
        first = SourceDocument("same-document", ITEM.item_id, "첫 페이지",
                               SourceRef("pdf", "plant.pdf", "https://example.org/plant.pdf", 1),
                               "local-query", "2026-10-22T00:00:00+00:00")
        second = replace(first, content="둘째 페이지", source=replace(first.source, page=2))
        path = self.path / "bundle.json"
        path.write_text(json.dumps([asdict(first), asdict(second)]), encoding="utf-8")
        self.assertEqual([doc.source.page for doc in load_document_bundle(path, ITEM.item_id)], [1, 2])
        path.write_text(json.dumps([asdict(first), asdict(first)]), encoding="utf-8")
        with self.assertRaises(ValueError):
            load_document_bundle(path, ITEM.item_id)

    def test_source_registry_deduplicates_and_does_not_store_api_keys(self):
        path = self.path / "sources.csv"
        path.write_text("source_id,url_or_path,api_key\nold,https://example.org/old,private\n", encoding="utf-8")
        document = SourceDocument("d", ITEM.item_id, "본문",
                                  SourceRef("wikipedia", "제목", "https://example.org/new?token=private"),
                                  "query", "2026-10-22T00:00:00+00:00")
        record_sources(path, [document, document])
        record_sources(path, [document])
        text = path.read_text(encoding="utf-8")
        self.assertNotIn("private", text)
        self.assertNotIn("api_key", text)
        self.assertEqual(len(list(csv.DictReader(StringIO(text)))), 2)

    def test_collection_and_evaluation_dry_runs_do_not_call_external_services(self):
        context = runtime(self.path)
        questions = [{"item_id": ITEM.item_id, "question": f"질문 {i}"} for i in range(5)]
        with patch("sys.stdout", new_callable=StringIO):
            collect(ITEM.item_id, "관리", dry_run=True, context=context)
        self.assertFalse(evaluate(questions, context, dry_run=True)["executed"])
        context.model.invoke.assert_not_called()
        self.assertEqual(context.stores[1].writes, [])

    def test_evaluation_records_same_questions_without_fabricated_scores(self):
        context = runtime(self.path, ["일반 답변", "근거 답변 [근거 1]"] * 5)
        questions = [{"item_id": ITEM.item_id, "question": f"질문 {i}"} for i in range(5)]
        report = evaluate(questions, context)
        self.assertEqual(len(report["results"]), 5)
        self.assertEqual(context.model.invoke.call_count, 10)
        for entry, question in zip(report["results"], questions):
            self.assertEqual(entry["question"], question["question"])
            self.assertTrue(entry["with_rag"]["cited_evidence"])
            self.assertTrue(all(value is None for value in entry["review"].values()))
        with self.assertRaises(ValueError):
            evaluate(questions[:4], context)


class StreamlitTests(unittest.TestCase):
    def setUp(self):
        import streamlit as st
        st.cache_resource.clear()
        self.addCleanup(st.cache_resource.clear)
        temporary = TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.path = Path(temporary.name)

    def _app(self, context):
        from streamlit.testing.v1 import AppTest
        patches = (
            patch("src.ui.layout.load_settings", side_effect=lambda: deepcopy(context.settings)),
            patch("src.ui.layout.load_domain", return_value=context.domain),
            patch("src.ui.layout.Runtime", return_value=context),
        )
        for item in patches:
            item.start()
            self.addCleanup(item.stop)
        return AppTest.from_file(str(Path(__file__).resolve().parents[2] / "app.py"), default_timeout=20).run()

    def test_chat_switching_items_restores_history_and_clear_is_scoped(self):
        second = replace(ITEM, item_id="plant-2", title="몬스테라")
        context = runtime(self.path, ["첫 답변 [근거 1]", "둘째 답변 [근거 1]"], items=[ITEM, second])
        app = self._app(context)
        self.assertFalse(app.exception)
        app.chat_input[0].set_value("첫 질문").run()
        self.assertFalse(app.exception)
        self.assertEqual(len(app.session_state["histories"][ITEM.item_id]), 2)
        app.selectbox(key="selected_item_id").select(second.item_id).run()
        self.assertEqual(len(app.chat_message), 0)
        app.chat_input[0].set_value("둘째 질문").run()
        app.selectbox(key="selected_item_id").select(ITEM.item_id).run()
        self.assertEqual(len(app.chat_message), 2)
        next(button for button in app.button if button.label == "이 식물의 대화 지우기").click().run()
        self.assertEqual(len(app.chat_message), 0)
        self.assertEqual(len(app.session_state["histories"][second.item_id]), 2)
        self.assertFalse(app.error)

    def test_discovery_result_selects_item_and_guide_shows_cited_evidence(self):
        context = runtime(self.path, [
            '{"item_ids":["plant-1"],"constraints":[{"field":"light","operator":"eq","value":"간접광"}]}',
            "관리 가이드 [근거 1]",
        ])
        app = self._app(context)
        app.text_area[0].set_value("간접광")
        next(button for button in app.button if button.label == "조건에 맞는 식물 찾기").click().run()
        self.assertEqual(app.session_state["discovery_results"], [ITEM.item_id])
        app.button(key=f"select_{ITEM.item_id}").click().run()
        self.assertEqual(app.session_state["selected_item_id"], ITEM.item_id)
        app.text_area[1].set_value("북향 창가")
        next(button for button in app.button if button.label == "관리 가이드 만들기").click().run()
        self.assertTrue(app.session_state["care_guides"][ITEM.item_id].cited_evidence)
        self.assertTrue(any("[근거 1]" in expander.label for expander in app.expander))
        self.assertFalse(app.exception)
        self.assertFalse(app.error)


if __name__ == "__main__":
    unittest.main()
