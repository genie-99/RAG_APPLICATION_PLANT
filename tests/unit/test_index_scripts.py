"""색인 실행 명령의 입력 연결, PDF 전체 전달, 미리보기와 실패 처리를 검증한다.

실행: python -m unittest discover -s tests/unit -p test_index_scripts.py -v
파일 로더·청킹·색인은 실제 함수를, PDF 추출·Chroma 연결은 테스트 대역을 사용한다.
"""

from contextlib import ExitStack, redirect_stdout
from io import StringIO
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from scripts import index_documents, index_items
from test_indexing import MemoryStore


class IndexScriptTests(unittest.TestCase):
    def setUp(self):
        self.stack = ExitStack()
        self.addCleanup(self.stack.close)
        self.root = Path(self.stack.enter_context(TemporaryDirectory()))
        self.directory = self.root / "documents"
        self.directory.mkdir()
        self.items_path = self.root / "items.json"
        self.items_path.write_text(json.dumps([
            {
                "plant_id": f"plant-{index:04d}", "name": f"식물 {index}",
                "summary": "요약", "attributes": {"light": "반음지"},
                "source": {"source_type": "item_metadata", "title": "원문", "uri": "https://example.org/plant"},
            }
            for index in (1, 2)
        ]), encoding="utf-8")
        for index in (1, 2):
            (self.directory / f"plant-{index:04d}_guide.pdf").write_bytes(b"%PDF-test-fixture")
        self.settings = {
            "paths": {
                "items": str(self.items_path), "raw_documents": str(self.directory),
                "collection_cache": str(self.root / "cache"), "vector_store": str(self.root / "chroma"),
            },
            "collections": {"items": "item_metadata", "documents": "external_documents"},
            "chunking": {"chunk_size": 8, "chunk_overlap": 2},
        }
        self.domain = {"minimum_items": 2, "item_text_fields": ["title", "attributes"]}
        self.item_store, self.document_store = MemoryStore(), MemoryStore()
        for module in (index_items, index_documents):
            self.stack.enter_context(patch.object(module, "load_settings", return_value=self.settings))
        self.stack.enter_context(patch.object(index_items, "load_domain", return_value=self.domain))
        self.item_factory = self.stack.enter_context(patch.object(
            index_items, "create_stores", return_value=(self.item_store, self.document_store),
        ))
        self.document_factory = self.stack.enter_context(patch.object(
            index_documents, "create_stores", return_value=(self.item_store, self.document_store),
        ))
        self.pages = [
            {"page": 1, "text": "sunlight and watering guide"},
            {"page": 3, "text": "leaf and root care"},
        ]
        self.extractor = self.stack.enter_context(patch(
            "src.collectors.pdf_text.extract_pdf_pages", return_value=self.pages,
        ))
        self.output = StringIO()
        self.stack.enter_context(redirect_stdout(self.output))

    def test_rag1_uses_configured_minimum_and_fields_and_only_first_store(self):
        self.assertEqual(index_items.run(), 2)
        self.assertEqual(index_items.run(), 2)
        self.assertEqual(set(self.item_store.records), {"plant-0001", "plant-0002"})
        self.assertEqual(self.document_store.records, {})
        text = self.item_store.records["plant-0001"][0]
        self.assertIn("광량: 반음지", text)
        self.assertNotIn("설명:", text)
        self.assertIn("변화: +0", self.output.getvalue())
        self.assertIn("RAG1 색인 완료", self.output.getvalue())

    def test_rag1_dry_run_builds_text_without_opening_a_store(self):
        index_items.main(["--dry-run"])
        self.item_factory.assert_not_called()
        self.assertIn("생성한 검색 텍스트 수: 2", self.output.getvalue())
        self.assertEqual(self.item_store.records, {})
        self.assertNotIn("RAG1 색인 완료", self.output.getvalue())

    def test_rag1_rejects_insufficient_items_and_invalid_minimum(self):
        for minimum in (3, 0, True, "2"):
            self.domain["minimum_items"] = minimum
            with self.subTest(minimum=minimum), self.assertRaises(ValueError):
                index_items.run()
        self.item_factory.assert_not_called()

    def test_rag1_dry_run_rejects_empty_generated_text(self):
        self.domain["item_text_fields"] = []
        with self.assertRaisesRegex(ValueError, "비어 있는 검색 텍스트"):
            index_items.run(dry_run=True)
        self.item_factory.assert_not_called()

    def test_rag2_reads_raw_pdfs_and_keeps_all_pages_in_the_second_store(self):
        # RAG2는 items.json/중간 JSON 경로 없이도 PDF의 출처와 식물 ID를 사용한다.
        self.settings["paths"].pop("items")
        count = index_documents.run()
        self.assertEqual(index_documents.run(), count)
        self.assertEqual(len(self.document_store.records), count)
        self.assertEqual(self.item_store.records, {})
        for item_id in ("plant-0001", "plant-0002"):
            metadata = [row[1] for row in self.document_store.records.values() if row[1]["item_id"] == item_id]
            self.assertEqual({row["page"] for row in metadata}, {1, 3})
            self.assertTrue(all(row["source_type"] == "pdf" for row in metadata))
        self.assertIn("읽은 PDF 수: 2", self.output.getvalue())
        self.assertIn("변화: +0", self.output.getvalue())

    def test_rag2_uses_current_chunking_settings_when_reindexing(self):
        first_count = index_documents.run()
        self.settings["chunking"]["chunk_size"] = 100
        self.assertEqual(index_documents.run(), 4)
        self.assertGreater(first_count, 4)
        self.assertEqual(len(self.document_store.records), 4)
        self.assertEqual({row[1]["page"] for row in self.document_store.records.values()}, {1, 3})

    def test_rag2_dry_run_reads_and_chunks_without_opening_a_store(self):
        index_documents.main(["--dry-run"])
        self.document_factory.assert_not_called()
        self.assertEqual(self.extractor.call_count, 2)
        self.assertIn("본문이 있는 페이지 수: 4", self.output.getvalue())
        self.assertIn("생성한 청크 수:", self.output.getvalue())
        self.assertEqual(self.document_store.records, {})
        self.assertFalse((self.root / "chroma").exists())

    def test_bad_chunking_configuration_fails_before_pdf_or_db_work(self):
        self.settings["chunking"]["chunk_overlap"] = 8
        with self.assertRaisesRegex(ValueError, "chunk_overlap"):
            index_documents.run()
        self.extractor.assert_not_called()
        self.document_factory.assert_not_called()

    def test_pdf_failure_does_not_index_an_incomplete_document_set(self):
        self.extractor.side_effect = [self.pages, RuntimeError("PDF 추출 실패")]
        with self.assertRaisesRegex(SystemExit, "RAG2 색인 실패"):
            index_documents.main([])
        self.document_factory.assert_not_called()
        self.assertEqual(self.document_store.records, {})
        self.assertNotIn("RAG2 색인 완료", self.output.getvalue())

    def test_duplicate_page_ids_are_rejected_before_opening_a_store(self):
        self.extractor.return_value = [self.pages[0], self.pages[0]]
        with self.assertRaisesRegex(ValueError, "중복된 청크 ID"):
            index_documents.run()
        self.document_factory.assert_not_called()

    def test_empty_pdf_input_is_not_reported_as_success(self):
        directory = self.root / "empty"
        directory.mkdir()
        self.settings["paths"]["raw_documents"] = str(directory)
        with self.assertRaisesRegex(SystemExit, "읽을 PDF가 없습니다"):
            index_documents.main([])
        self.document_factory.assert_not_called()
        self.assertNotIn("RAG2 색인 완료", self.output.getvalue())

    def test_missing_packages_produce_a_failure_without_a_success_message(self):
        for module, factory, name in (
            (index_items, self.item_factory, "RAG1"),
            (index_documents, self.document_factory, "RAG2"),
        ):
            factory.side_effect = ModuleNotFoundError("저장소 라이브러리 설치 필요")
            with self.subTest(name=name), self.assertRaisesRegex(SystemExit, "라이브러리 설치 필요"):
                module.main([])
            self.assertNotIn(f"{name} 색인 완료", self.output.getvalue())

    def test_storage_count_mismatch_is_not_reported_as_success(self):
        for module, function, name in (
            (index_items, "index_items", "RAG1"),
            (index_documents, "index_document_chunks", "RAG2"),
        ):
            with self.subTest(name=name), patch.object(module, function, return_value=0):
                with self.assertRaisesRegex(SystemExit, "저장 확인"):
                    module.main([])
            self.assertNotIn(f"{name} 색인 완료", self.output.getvalue())

    def test_external_api_error_does_not_expose_response_body_or_report_success(self):
        class TestAPIError(Exception):
            pass

        for module, function, name in (
            (index_items, "index_items", "RAG1"),
            (index_documents, "index_document_chunks", "RAG2"),
        ):
            with self.subTest(name=name), patch.object(module, function, side_effect=TestAPIError("secret-token")):
                with self.assertRaises(SystemExit) as error:
                    module.main([])
            self.assertIn("TestAPIError", str(error.exception))
            self.assertNotIn("secret-token", str(error.exception))
            self.assertNotIn(f"{name} 색인 완료", self.output.getvalue())


if __name__ == "__main__":
    unittest.main()
