"""색인의 중복 방지, 문서별 갱신 범위, 실패 시 기존 데이터 보존을 확인한다.

실행: python -m unittest discover -s tests/unit -p test_indexing.py -v
기본 테스트는 메모리 저장소를 사용한다. Chroma 설치 시 실제 DB 테스트도 실행한다.
모든 테스트에서 외부 임베딩 API를 호출하지 않는다.
"""

from dataclasses import replace
import importlib.util
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from src.models import DomainItem, SourceDocument, SourceRef
from src.vectorstore.chunking import split_document
from src.vectorstore.indexing import index_document_chunks, index_items


SOURCE = SourceRef("public_api", "Care guide", "https://example.org/care")


def make_item(item_id="plant-1", **attributes):
    return DomainItem(item_id, "스킨답서스", "실내 식물", attributes, SOURCE)


def make_chunks(text="abcdefghijk", item_id="plant-1", document_id="guide", page=None):
    document = SourceDocument(
        document_id, item_id, text,
        replace(SOURCE, source_type="pdf", page=page),
        "식물 관리", "2026-10-21T09:00:00+09:00",
    )
    return split_document(document, chunk_size=5, chunk_overlap=1)


class MemoryStore:
    """Chroma의 ID 조회/메타데이터 병합 동작을 재현하는 테스트 대역."""

    def __init__(self):
        self.records = {}
        self.writes = []
        self.deletions = []

    def add_texts(self, texts, metadatas, ids):
        self.writes.append(list(ids))
        for record_id, text, metadata in zip(ids, texts, metadatas, strict=True):
            merged = dict(self.records.get(record_id, (None, {}))[1])
            for key, value in metadata.items():
                if value is None:
                    merged.pop(key, None)
                else:
                    merged[key] = value
            self.records[record_id] = (text, merged)
        return ids

    def get(self, ids=None, where=None, include=None):
        # DB는 입력 순서대로 결과를 반환할 의무가 없으므로 역순으로 반환한다.
        selected = [key for key in reversed(self.records) if ids is None or key in ids]
        if where is not None:
            conditions = where["$and"]
            selected = [
                key for key in selected
                if all(
                    self.records[key][1].get(field) == value
                    for condition in conditions for field, value in condition.items()
                )
            ]
        result = {"ids": selected}
        include = ["documents", "metadatas"] if include is None else include
        if "documents" in include:
            result["documents"] = [self.records[key][0] for key in selected]
        if "metadatas" in include:
            result["metadatas"] = [dict(self.records[key][1]) for key in selected]
        return result

    def delete(self, ids):
        self.deletions.append(list(ids))
        for record_id in ids:
            self.records.pop(record_id, None)


class IndexingTests(unittest.TestCase):
    def setUp(self):
        self.store = MemoryStore()

    def test_items_keep_types_sources_and_one_record_per_item(self):
        item = make_item(light="반음지", toxicity=None, edible=False, score=0, aliases=["pothos"])
        self.assertEqual(index_items([item, make_item("plant-2")], self.store, {}), 2)
        text, metadata = self.store.records["plant-1"]
        self.assertIn("식물명: 스킨답서스", text)
        self.assertIn("pothos", text)
        self.assertNotIn("aliases", metadata)
        self.assertNotIn("toxicity", metadata)
        self.assertIs(metadata["edible"], False)
        self.assertEqual(metadata["score"], 0)
        self.assertEqual(metadata["source_uri"], SOURCE.uri)
        self.assertEqual(metadata["source_title"], SOURCE.title)
        self.assertEqual(metadata["title"], item.title)
        self.assertEqual(index_items([item], self.store, {}), 1)
        self.assertEqual(len(self.store.records), 2)

    def test_item_updates_remove_obsolete_metadata_including_unknown_values(self):
        original = replace(make_item(light="양지", toxicity=True, old_field="old"),
                           source=replace(SOURCE, page=2))
        index_items([original], self.store, {})
        updated = replace(make_item(light="반음지", toxicity=None), title="새 이름")
        self.assertEqual(index_items([updated], self.store, {}), 1)
        text, metadata = self.store.records["plant-1"]
        self.assertIn("새 이름", text)
        self.assertEqual(metadata["light"], "반음지")
        for key in ("toxicity", "old_field", "page"):
            self.assertNotIn(key, metadata)

    def test_invalid_items_are_rejected_before_any_write(self):
        invalid = [
            make_item(" "), make_item(light=float("nan")),
            make_item(**{"source_uri": "wrong"}), make_item(**{"chroma:document": "wrong"}),
            replace(make_item(), source=replace(SOURCE, page=True)),
        ]
        for item in invalid:
            with self.subTest(item=item), self.assertRaises(ValueError):
                index_items([make_item("plant-2"), item], self.store, {})
        with self.assertRaises(ValueError):
            index_items([make_item(), make_item()], self.store, {})
        with self.assertRaises(ValueError):
            index_items([make_item()], self.store, {"item_text_fields": []})
        self.assertEqual(self.store.writes, [])

    def test_identity_collision_is_checked_across_all_batches_before_writing(self):
        self.store.records["plant-3"] = ("foreign", {"item_id": "another-plant"})
        with patch("src.vectorstore.indexing._BATCH_SIZE", 2), self.assertRaises(ValueError):
            index_items([make_item(f"plant-{i}") for i in range(1, 4)], self.store, {})
        self.assertEqual(self.store.writes, [])
        self.assertEqual(self.store.records["plant-3"][0], "foreign")

    def test_document_reindex_removes_only_stale_chunks_in_the_same_scope(self):
        original = make_chunks()
        other_item = make_chunks(item_id="plant-2")
        other_document = make_chunks(document_id="other-guide")
        index_document_chunks(original + other_item + other_document, self.store)
        other_ids = {chunk.chunk_id for chunk in other_item + other_document}
        others_before = {key: self.store.records[key] for key in other_ids}
        shorter = make_chunks("NEW")
        self.assertEqual(index_document_chunks(shorter, self.store), 1)
        self.assertEqual(index_document_chunks(shorter, self.store), 1)
        self.assertEqual(set(self.store.records), other_ids | {shorter[0].chunk_id})
        self.assertEqual({key: self.store.records[key] for key in other_ids}, others_before)
        self.assertEqual(self.store.records[shorter[0].chunk_id][0], "NEW")

    def test_pdf_pages_are_indexed_together_and_keep_original_provenance(self):
        first = make_chunks(" a\nb ", page=1)
        second = make_chunks("leaf", page=2)
        self.assertEqual(index_document_chunks(first + second, self.store), 2)
        for chunk in first + second:
            text, metadata = self.store.records[chunk.chunk_id]
            self.assertEqual(text, chunk.text)
            self.assertEqual(metadata["page"], chunk.source.page)
            self.assertEqual(metadata["chunk_index"], 0)
            self.assertEqual(metadata["query"], "식물 관리")
            self.assertEqual(metadata["collected_at"], "2026-10-21T09:00:00+09:00")
        # 원문에서 2쪽이 없어졌다면 새 전체 청크 목록에 빠진 2쪽만 정리한다.
        self.assertEqual(index_document_chunks(first, self.store), 1)
        self.assertEqual(set(self.store.records), {first[0].chunk_id})

    def test_empty_input_does_not_delete_existing_data(self):
        index_document_chunks(make_chunks(), self.store)
        before = dict(self.store.records)
        self.assertEqual(index_document_chunks([], self.store), 0)
        self.assertEqual(index_items([], self.store, {}), 0)
        self.assertEqual(self.store.records, before)
        self.assertEqual(self.store.deletions, [])

    def test_invalid_chunks_are_rejected_before_any_write(self):
        chunk = make_chunks("abc")[0]
        invalid = [
            replace(chunk, text=" "), replace(chunk, chunk_id=""),
            replace(chunk, document_id=""), replace(chunk, chunk_index=-1),
            replace(chunk, query=None), replace(chunk, source=replace(SOURCE, page=0)),
        ]
        for bad in invalid:
            with self.subTest(chunk=bad), self.assertRaises(ValueError):
                index_document_chunks([make_chunks(item_id="plant-2")[0], bad], self.store)
        with self.assertRaises(ValueError):
            index_document_chunks([chunk, chunk], self.store)
        self.assertEqual(self.store.writes, [])

    def test_chunk_id_cannot_overwrite_another_document(self):
        original = make_chunks("old")[0]
        index_document_chunks([original], self.store)
        bad = replace(original, item_id="plant-2", text="new")
        with self.assertRaises(ValueError):
            index_document_chunks([bad], self.store)
        self.assertEqual(self.store.records[original.chunk_id][0], "old")
        self.assertEqual(self.store.deletions, [])

    def test_partial_embedding_failure_keeps_old_chunks_and_can_be_retried(self):
        original = make_chunks("abcdefghijklmnopqrstuvwx")
        index_document_chunks(original, self.store)
        old_ids = set(self.store.records)
        updated = make_chunks("NEW123456789")
        write = self.store.add_texts
        calls = 0

        def fail_second_batch(**kwargs):
            nonlocal calls
            calls += 1
            if calls == 2:
                raise RuntimeError("embedding unavailable")
            return write(**kwargs)

        with patch("src.vectorstore.indexing._BATCH_SIZE", 2), patch.object(
            self.store, "add_texts", side_effect=fail_second_batch
        ), self.assertRaisesRegex(RuntimeError, "embedding unavailable"):
            index_document_chunks(updated, self.store)
        self.assertEqual(set(self.store.records), old_ids)
        self.assertEqual(self.store.deletions, [])
        self.assertEqual(index_document_chunks(updated, self.store), len(updated))
        self.assertEqual(set(self.store.records), {chunk.chunk_id for chunk in updated})

    def test_missing_persisted_id_is_reported_as_failure(self):
        with patch.object(self.store, "add_texts", return_value=["plant-1"]):
            with self.assertRaises(RuntimeError):
                index_items([make_item()], self.store, {})
        self.assertEqual(self.store.records, {})

    def test_silently_ignored_update_is_detected_before_old_chunk_cleanup(self):
        index_document_chunks(make_chunks(), self.store)
        before = dict(self.store.records)
        with patch.object(self.store, "add_texts", return_value=[]), self.assertRaises(RuntimeError):
            index_document_chunks(make_chunks("NEW"), self.store)
        self.assertEqual(self.store.records, before)
        self.assertEqual(self.store.deletions, [])

    def test_silently_ignored_deletion_is_reported_as_failure(self):
        index_document_chunks(make_chunks(), self.store)
        with patch.object(self.store, "delete"), self.assertRaises(RuntimeError):
            index_document_chunks(make_chunks("NEW"), self.store)


HAS_CHROMA = all(importlib.util.find_spec(name) is not None
                 for name in ("chromadb", "langchain_chroma", "langchain_core"))


@unittest.skipUnless(HAS_CHROMA, "Chroma/LangChain packages are not installed")
class IndexingIntegrationTests(unittest.TestCase):
    def test_real_chroma_upsert_metadata_removal_and_scoped_cleanup(self):
        # 프로세스 종료 후 임시 폴더를 정리해 Windows의 DB 파일 잠금을 피한다.
        script = r'''
import sys
from dataclasses import replace
import chromadb
from chromadb.config import Settings
from langchain_chroma import Chroma
from langchain_core.embeddings import Embeddings
from src.models import DomainItem, SourceDocument, SourceRef
from src.vectorstore.chunking import split_document
from src.vectorstore.indexing import index_items, index_document_chunks

class OfflineEmbeddings(Embeddings):
    def embed_documents(self, texts):
        return [[1.0, 0.0] if "water" in text else [0.0, 1.0] for text in texts]
    def embed_query(self, text):
        return self.embed_documents([text])[0]

client = chromadb.PersistentClient(path=sys.argv[1], settings=Settings(anonymized_telemetry=False))
stores = []
for name in ("test_items", "test_documents"):
    client.get_or_create_collection(name, embedding_function=None)
    stores.append(Chroma(client=client, collection_name=name,
                         embedding_function=OfflineEmbeddings(), create_collection_if_not_exists=False))
items, documents = stores
source = SourceRef("pdf", "Care guide", "https://example.org/guide", page=2)
item = DomainItem("plant-1", "Plant", "water", {"toxicity": True, "light": "sun"}, source)
assert index_items([item], items, {}) == 1
updated = replace(item, attributes={"toxicity": None}, source=replace(source, page=None))
assert index_items([updated], items, {}) == 1
metadata = items.get(ids=["plant-1"])["metadatas"][0]
assert "toxicity" not in metadata and "light" not in metadata and "page" not in metadata

document = SourceDocument("guide", "plant-1", "water care for leaves", source, "care", "")
original = split_document(document, 8, 2)
other = split_document(replace(document, item_id="plant-2"), 8, 2)
assert index_document_chunks(original + other, documents) == len(original + other)
shorter = split_document(replace(document, content="water"), 8, 2)
assert index_document_chunks(shorter, documents) == 1
assert index_document_chunks(shorter, documents) == 1
assert set(documents.get()["ids"]) == {chunk.chunk_id for chunk in shorter + other}
assert documents.similarity_search("water", k=1, filter={"item_id": "plant-1"})[0].page_content == "water"
assert items.get()["ids"] == ["plant-1"]
'''
        with TemporaryDirectory() as temporary:
            result = subprocess.run(
                [sys.executable, "-B", "-X", "utf8", "-c", script, temporary],
                cwd=Path(__file__).resolve().parents[2], capture_output=True,
                text=True, encoding="utf-8", timeout=60,
            )
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertTrue((Path(temporary) / "chroma.sqlite3").is_file())


if __name__ == "__main__":
    unittest.main()
