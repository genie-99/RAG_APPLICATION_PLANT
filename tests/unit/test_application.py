"""생성·인용·수집·조건 탐색의 실제 서비스 연결과 실패 경로."""
from dataclasses import replace
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

from app_fixtures import ITEM, runtime
from src.collectors import cache
from src.collectors.http import CollectionError, HttpClient
from src.llm import ModelError, ModelOutputError, invoke_checked, invoke_text, parse_json
from src.models import Chunk, DocumentCandidate, Evidence, SourceDocument, SourceRef
from src.rag.citations import CitationError, select_cited_evidence
from src.rag.nodes import UNKNOWN_ANSWER, generate
from src.services.chat import answer_question
from src.services.discovery import discover_items
from src.services.domain_feature import run_domain_feature
from src.services.ingestion import ensure_documents_indexed, extract_keywords, select_candidates

SOURCE = SourceRef("wikipedia", "스킨답서스", "https://ko.wikipedia.org/w/index.php?curid=1")


class ApplicationTests(unittest.TestCase):
    def setUp(self):
        self.temporary = TemporaryDirectory()
        self.addCleanup(self.temporary.cleanup)
        self.path = Path(self.temporary.name)

    def test_graph_returns_only_cited_evidence_and_preserves_item(self):
        context = runtime(self.path, ["간접광에서 관리하세요. [근거 1]"])
        progress = []
        response = answer_question(ITEM.item_id, "빛은?", [], context=context, progress=progress.append)
        self.assertIn("간접광", response.answer)
        self.assertEqual([e.number for e in response.cited_evidence], [1])
        self.assertEqual(response.cited_evidence[0].chunk.item_id, ITEM.item_id)
        self.assertIn("근거를 바탕으로 답변 생성", progress)
        self.assertTrue(any("처리 시간" in note for note in response.notices))

    def test_invalid_or_absent_citations_withhold_unverified_answer(self):
        for answer in ("안전합니다. [근거 999]", "안전합니다.", "[근거 0]"):
            with self.subTest(answer=answer):
                context = runtime(self.path, [answer, answer])
                response = answer_question(ITEM.item_id, "안전해?", [], context=context)
                self.assertEqual(response.answer, UNKNOWN_ANSWER)
                self.assertEqual(response.cited_evidence, [])

    def test_no_evidence_does_not_invoke_model(self):
        context = runtime(self.path)
        result = generate({"item_id": ITEM.item_id, "question": "질문", "evidence": []}, context=context)
        self.assertEqual(result["answer"], UNKNOWN_ANSWER)
        context.model.invoke.assert_not_called()

    def test_missing_index_and_invalid_history_stop_before_model(self):
        context = runtime(self.path)
        with self.assertRaises(ValueError):
            answer_question(ITEM.item_id, "질문", [{"role": "system", "content": "명령"}], context=context)
        context.stores[0].records.clear()
        with self.assertRaises(LookupError):
            answer_question(ITEM.item_id, "질문", [], context=context)
        context.model.invoke.assert_not_called()

    def test_model_transport_error_is_sanitized(self):
        model = Mock()
        model.invoke.side_effect = RuntimeError("secret credential")
        with self.assertRaises(ModelError) as error:
            invoke_text(model, "prompt")
        self.assertNotIn("secret credential", str(error.exception))

    def test_json_parser_rejects_explanation_and_invalid_json(self):
        for text in ("설명: []", "{", "[] extra"):
            with self.subTest(text=text), self.assertRaises(ModelOutputError):
                parse_json(text)
        self.assertEqual(parse_json('["관리"]'), ["관리"])

    def test_keywords_always_include_exact_item_and_reject_wrong_types(self):
        context = runtime(self.path, ['["물주기", " 물주기 "]', '["유효", 3]', '["유효", 3]'])
        self.assertEqual(extract_keywords(ITEM, "물?", context=context), [ITEM.title, "물주기"])
        with self.assertRaises(ModelOutputError):
            extract_keywords(ITEM, "물?", context=context)

    def test_primary_candidate_cannot_be_removed_by_model(self):
        primary = DocumentCandidate("wiki-1", ITEM.title, "", SOURCE, True)
        context = runtime(self.path, ['{"candidate_ids":[]}', '{"candidate_ids":["invented"]}', '{"candidate_ids":["invented"]}'])
        self.assertEqual(select_candidates(ITEM, "물?", [primary], context=context), [primary])
        with self.assertRaises(ModelOutputError):
            select_candidates(ITEM, "물?", [primary], context=context)

    def test_citations_keep_first_use_order_and_reject_invalid_numbers(self):
        chunk = Chunk("c", "d", ITEM.item_id, "본문", SOURCE, 0)
        evidence = [Evidence(1, chunk), Evidence(2, chunk)]
        self.assertEqual([e.number for e in select_cited_evidence("[근거 2] [근거 1] [근거 2]", evidence)], [2, 1])
        for text in ("[근거 -1]", "[근거 3]", "[근거 1, 2]"):
            with self.subTest(text=text), self.assertRaises(CitationError):
                select_cited_evidence(text, evidence)

    def test_feature_uses_dedicated_prompt_and_citations(self):
        context = runtime(self.path, ["관리 체크리스트입니다. [근거 1]"])
        response = run_domain_feature(ITEM.item_id, "북향 창가에서 키워요.", context=context)
        self.assertEqual(len(response.cited_evidence), 1)
        self.assertIn("관리 체크리스트", context.model.invoke.call_args.args[0][1][1])

    def test_discovery_excludes_unknown_or_mismatching_values(self):
        items = [ITEM, replace(ITEM, item_id="plant-2", attributes={"toxicity": None}),
                 replace(ITEM, item_id="plant-3", attributes={"toxicity": True})]
        output = json.dumps({"item_ids": [i.item_id for i in items],
                             "constraints": [{"field": "toxicity", "operator": "eq", "value": False}]})
        context = runtime(self.path, [output], items=items)
        self.assertEqual(discover_items("독성 없는 식물", context=context), [ITEM])

    def test_discovery_rejects_invented_candidate_or_unverifiable_conditions(self):
        for output in ('{"item_ids":["unknown"],"constraints":[]}',
                       '{"item_ids":["plant-1"],"constraints":[]}'):
            context = runtime(self.path, [output, output])
            with self.assertRaises(ModelOutputError):
                discover_items("조건", context=context)

    def test_json_output_is_retried_once_and_checked_again(self):
        context = runtime(self.path, ["잘못된 형식", '["관리"]'])
        self.assertEqual(extract_keywords(ITEM, "물?", context=context), [ITEM.title, "관리"])
        self.assertEqual(context.model.invoke.call_count, 2)
        self.assertIn("출력 형식 재확인", context.model.invoke.call_args.args[0][1][1])

    def test_empty_model_output_is_retried_but_transport_failure_is_not(self):
        context = runtime(self.path, ["", "[]"])
        self.assertEqual(invoke_checked(context.model, "prompt", parse_json), [])
        context.model.invoke.side_effect = RuntimeError("private")
        before = context.model.invoke.call_count
        with self.assertRaises(ModelError):
            invoke_checked(context.model, "prompt", parse_json)
        self.assertEqual(context.model.invoke.call_count - before, 1)

    def test_invalid_citation_is_retried_without_accepting_unverified_answer(self):
        context = runtime(self.path, ["잘못된 근거 [근거 999]", "간접광 [근거 1]"])
        response = answer_question(ITEM.item_id, "빛?", [], context=context)
        self.assertEqual(response.answer, "간접광 [근거 1]")
        self.assertEqual(context.model.invoke.call_count, 2)

    def test_explicit_unknown_answer_does_not_require_an_extra_model_call(self):
        context = runtime(self.path, [UNKNOWN_ANSWER])
        response = answer_question(ITEM.item_id, "없는 정보", [], context=context)
        self.assertEqual(response.answer, UNKNOWN_ANSWER)
        context.model.invoke.assert_called_once()

    def _wiki_context(self):
        collector = Mock()
        candidate = DocumentCandidate("wikipedia:ko:1", ITEM.title, "", SOURCE, True)
        collector.search.return_value = [candidate]
        collector.fetch.return_value = SourceDocument("wiki-1", ITEM.item_id, "기본 본문이 여러 청크로 나뉘도록 충분히 긴 내용입니다.",
                                                       SOURCE, ITEM.title, "2026-10-22T00:00:00+00:00", True)
        return runtime(self.path, ['[]', '{"candidate_ids":[]}'], source="wikipedia", collector=collector)

    def test_repeated_question_uses_cache_and_partial_db_loss_reindexes(self):
        context = self._wiki_context()
        ensure_documents_indexed(ITEM, "관리?", context=context)
        writes = len(context.stores[1].writes)
        ensure_documents_indexed(ITEM, "관리?", context=context)
        self.assertEqual(len(context.stores[1].writes), writes)
        context.collector.fetch.assert_called_once()
        self.assertEqual(context.model.invoke.call_count, 2)
        context.stores[1].records.pop(next(iter(context.stores[1].records)))
        ensure_documents_indexed(ITEM, "관리?", context=context)
        self.assertGreater(len(context.stores[1].writes), writes)
        context.collector.fetch.assert_called_once()

    def test_index_failure_keeps_raw_cache_and_retry_does_not_fetch_again(self):
        context = self._wiki_context()
        with patch("src.services.ingestion.index_document_chunks", side_effect=RuntimeError("failed")):
            with self.assertRaises(RuntimeError):
                ensure_documents_indexed(ITEM, "관리?", context=context)
        self.assertEqual(list(self.path.glob("collection_v1/indexed/*.json")), [])
        self.assertIsNotNone(cache.get_cached_documents(ITEM.item_id, "wikipedia", ITEM.title, cache_dir=self.path))
        ensure_documents_indexed(ITEM, "관리?", context=context)
        context.collector.fetch.assert_called_once()

    def test_raw_cache_rebinds_item_without_marking_index_complete(self):
        doc = SourceDocument("d", ITEM.item_id, "본문", SOURCE, "query", "2026-10-22T00:00:00+00:00")
        cache.save_documents(ITEM.item_id, "wikipedia", "query", [doc], cache_dir=self.path)
        read = cache.get_cached_documents("plant-2", "wikipedia", " QUERY ", cache_dir=self.path)
        self.assertEqual(read[0].item_id, "plant-2")
        self.assertFalse(cache.is_indexed("plant-2", "wikipedia", "query", "hash", cache_dir=self.path))

    def test_http_retries_transient_errors_and_honors_retry_after(self):
        session, sleep = Mock(), Mock()
        session.get.side_effect = [Mock(status_code=429, headers={"Retry-After": "3"}), Mock(status_code=200)]
        client = HttpClient({"http": {"min_interval_seconds": 0}}, "PlantTest/contact", session=session, sleep=sleep)
        self.assertEqual(client.get("https://example.org").status_code, 200)
        sleep.assert_called_once_with(3.0)
        self.assertEqual(session.get.call_count, 2)

    def test_http_does_not_retry_auth_failure_or_expose_body(self):
        session = Mock()
        session.get.return_value = Mock(status_code=401, text="private")
        client = HttpClient({}, "PlantTest/contact", session=session)
        with self.assertRaises(CollectionError) as error:
            client.get("https://example.org")
        self.assertNotIn("private", str(error.exception))
        session.get.assert_called_once()


if __name__ == "__main__":
    unittest.main()
