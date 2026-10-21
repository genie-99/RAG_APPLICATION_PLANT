"""PDF 출처 연결, 원본 쪽 번호, OCR 캐시와 청킹 입력 경로의 회귀 검사."""

import hashlib
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from src.collectors.local_files import load_pdf, load_pdf_directory
from src.collectors.pdf_text import extract_pdf_pages
from src.vectorstore.chunking import main, split_document


class PdfChunkingTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        self.directory = self.root / "documents"
        self.directory.mkdir()
        self.pdf = self.directory / "plant-0001_original.pdf"
        self.pdf.write_bytes(b"%PDF-fixture-v1")
        self.record = {
            "filename": self.pdf.name, "item_id": "plant-0001", "document_id": "original",
            "status": "saved", "source_uri": "https://www.nongsaro.go.kr/original",
            "original_filename": "원문.pdf", "downloaded_at": "2026-10-21T01:02:03+00:00",
            "sha256": hashlib.sha256(self.pdf.read_bytes()).hexdigest(),
        }
        self.pages = [{"page": 1, "text": "빛과 물주기 " * 20, "method": "pypdf"},
                      {"page": 2, "text": "", "method": "windows_ocr_ko"},
                      {"page": 3, "text": "번식 방법과 관리", "method": "windows_ocr_ko"}]

    def test_original_page_numbers_source_and_overlap_survive(self):
        with patch("src.collectors.pdf_text.extract_pdf_pages", return_value=self.pages):
            documents = load_pdf(self.pdf, "plant-0001", metadata=self.record)
        self.assertEqual([doc.source.page for doc in documents], [1, 3])
        chunks = [chunk for doc in documents for chunk in split_document(doc, 30, 8)]
        self.assertEqual(len({chunk.chunk_id for chunk in chunks}), len(chunks))
        for chunk in chunks:
            self.assertEqual(chunk.item_id, "plant-0001")
            self.assertEqual(chunk.source.source_type, "pdf")
            self.assertEqual(chunk.source.uri, self.record["source_uri"])
            self.assertEqual(chunk.collected_at, self.record["downloaded_at"])
        first_page = [chunk for chunk in chunks if chunk.source.page == 1]
        reconstructed = first_page[0].text + "".join(chunk.text[8:] for chunk in first_page[1:])
        self.assertEqual(reconstructed, documents[0].content)
        self.assertIn(":page-3:", chunks[-1].chunk_id)

    def test_other_plants_record_and_modified_pdf_are_rejected(self):
        with patch("src.collectors.pdf_text.extract_pdf_pages") as extractor:
            with self.assertRaisesRegex(ValueError, "식물 ID"):
                load_pdf(self.pdf, "plant-9999", metadata=self.record)
            self.pdf.write_bytes(b"changed after download")
            with self.assertRaisesRegex(ValueError, "해시"):
                load_pdf(self.pdf, "plant-0001", metadata=self.record)
            extractor.assert_not_called()

    def test_manual_pdf_preserves_local_file_source(self):
        with patch("src.collectors.pdf_text.extract_pdf_pages", return_value=self.pages):
            documents = load_pdf_directory(self.directory)
        self.assertEqual(documents[0].item_id, "plant-0001")
        self.assertEqual(documents[0].source.uri, self.pdf.resolve().as_uri())

    def test_empty_directory_is_not_reported_as_success(self):
        empty = self.root / "empty"
        empty.mkdir()
        with self.assertRaises(FileNotFoundError):
            load_pdf_directory(empty)

    def test_ocr_only_missing_pages_and_invalidate_cache_on_change(self):
        cache = self.root / "cache"
        text_pages = [{"page": 1, "text": "이미 들어 있는 글자", "method": "pypdf"},
                      {"page": 2, "text": "", "method": "pypdf"}]
        recognized = [{"page": 2, "text": "이미지 속 글자", "method": "windows_ocr_ko"}]
        with patch("src.collectors.pdf_text._read_text_layer", return_value=text_pages) as reader, \
             patch("src.collectors.pdf_text._windows_ocr", return_value=recognized) as ocr:
            first = extract_pdf_pages(self.pdf, cache)
            self.assertEqual(first, extract_pdf_pages(self.pdf, cache))
            self.assertEqual(first[0]["text"], "이미 들어 있는 글자")
            self.assertEqual(first[1]["text"], "이미지 속 글자")
            reader.assert_called_once()
            ocr.assert_called_once_with(self.pdf.resolve(), [2], cache.resolve())
            self.pdf.write_bytes(b"%PDF-fixture-v2")
            extract_pdf_pages(self.pdf, cache)
            self.assertEqual(reader.call_count, 2)
            self.assertEqual(ocr.call_count, 2)

    def test_unreadable_pdf_does_not_create_success_cache(self):
        cache = self.root / "cache"
        empty_page = [{"page": 1, "text": "", "method": "windows_ocr_ko"}]
        with patch("src.collectors.pdf_text._read_text_layer", return_value=empty_page), \
             patch("src.collectors.pdf_text._windows_ocr", return_value=empty_page):
            with self.assertRaisesRegex(ValueError, "글자를 추출하지 못했습니다"):
                extract_pdf_pages(self.pdf, cache)
        self.assertFalse((cache / "pdf_text").exists())

    def test_entrypoint_needs_neither_plants_json_nor_items_json(self):
        (self.directory / "pdf_download_manifest.json").write_text(json.dumps([self.record]), encoding="utf-8")
        output = self.root / "processed"
        settings = {"paths": {"raw_documents": str(self.directory), "processed_documents": str(output),
                              "collection_cache": str(self.root / "cache")},
                    "chunking": {"chunk_size": 30, "chunk_overlap": 8}}
        with patch("src.config.load_settings", return_value=settings), \
             patch("src.collectors.pdf_text.extract_pdf_pages", return_value=self.pages), \
             patch("builtins.print"):
            main()
        chunks = json.loads((output / "pdf_chunks.json").read_text(encoding="utf-8"))
        self.assertTrue(chunks)
        self.assertEqual({chunk["source"]["page"] for chunk in chunks}, {1, 3})
        self.assertTrue(all(chunk["source"]["source_type"] == "pdf" for chunk in chunks))


if __name__ == "__main__":
    unittest.main()
