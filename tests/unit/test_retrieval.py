"""항목 고정 근거, 검색 범위, 중복 제거와 출처 복원을 검증한다.

실행: python -m unittest discover -s tests/unit -p test_retrieval.py -v
실제 Chroma 테스트도 고정된 로컬 벡터를 사용하며 외부 API를 호출하지 않는다.
"""

import importlib.util
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unicodedata
import unittest
from unittest.mock import Mock, patch

from src.rag.retrieval import retrieve_evidence


def external_document(chunk_id="plant-1:guide:page-2:0", text="흙이 마르면 물을 줍니다."):
    return SimpleNamespace(
        page_content=text,
        metadata={
            "item_id": "plant-1", "document_id": "guide", "chunk_id": chunk_id,
            "chunk_index": 0, "source_type": "pdf", "source_title": "관리 안내",
            "source_uri": "https://example.org/guide.pdf", "page": 2,
            "query": "물주기", "collected_at": "2026-10-21T09:00:00+09:00",
        },
    )


class RetrievalTests(unittest.TestCase):
    def setUp(self):
        self.item_text = "식물명: 스킨답서스\n광량: 간접광"
        self.items = Mock()
        self.items.get.return_value = {
            "ids": ["plant-1"], "documents": [self.item_text],
            "metadatas": [{
                "item_id": "plant-1", "title": "스킨답서스",
                "source_type": "item_metadata", "source_title": "식물 목록",
                "source_uri": "data/raw/items.json",
            }],
        }
        self.documents = Mock()
        self.documents.similarity_search.return_value = []
        self.documents.max_marginal_relevance_search.return_value = []
        self.stores = (self.items, self.documents)

    def retrieve(self, **options):
        return retrieve_evidence(
            "plant-1", "물을 언제 주나요?", {"retrieval": options}, stores=self.stores,
        )

    def test_metadata_is_first_and_original_external_provenance_is_restored(self):
        document = external_document(text="  첫 줄\n두 번째 줄  ")
        self.documents.similarity_search.return_value = [document]
        result = self.retrieve(top_k=2)
        self.assertEqual([e.number for e in result], [1, 2])
        self.assertEqual(result[0].chunk.chunk_id, "plant-1")
        self.assertEqual(result[0].chunk.text, self.item_text)
        self.assertEqual(result[0].chunk.source.source_type, "item_metadata")
        chunk = result[1].chunk
        self.assertEqual(chunk.text, document.page_content)
        self.assertEqual(chunk.chunk_id, document.metadata["chunk_id"])
        self.assertEqual(chunk.document_id, "guide")
        self.assertEqual(chunk.source.source_type, "pdf")
        self.assertEqual(chunk.source.title, "관리 안내")
        self.assertEqual(chunk.source.uri, "https://example.org/guide.pdf")
        self.assertEqual(chunk.source.page, 2)
        self.assertEqual(chunk.chunk_index, 0)
        self.assertEqual(chunk.query, "물주기")
        self.assertEqual(chunk.collected_at, "2026-10-21T09:00:00+09:00")
        self.items.get.assert_called_once_with(ids=["plant-1"], include=["documents", "metadatas"])
        self.documents.similarity_search.assert_called_once_with(
            "물을 언제 주나요?", k=2, filter={"item_id": "plant-1"},
        )
        self.documents.max_marginal_relevance_search.assert_not_called()

    def test_mmr_preserves_the_same_item_filter_and_evidence_contract(self):
        self.documents.max_marginal_relevance_search.return_value = [external_document()]
        result = self.retrieve(search_type="mmr", top_k=2, fetch_k=9, lambda_mult=0.25)
        self.assertEqual([e.number for e in result], [1, 2])
        self.documents.max_marginal_relevance_search.assert_called_once_with(
            "물을 언제 주나요?", k=2, fetch_k=9, lambda_mult=0.25, filter={"item_id": "plant-1"},
        )
        self.documents.similarity_search.assert_not_called()

    def test_foreign_items_and_duplicate_ids_or_normalized_text_are_excluded(self):
        foreign = external_document("foreign")
        foreign.metadata = {"item_id": "plant-2"}
        self.documents.similarity_search.return_value = [
            foreign,
            external_document("same-as-item", "  식물명: 스킨답서스  광량: 간접광  "),
            external_document("water", "water\ncare"),
            external_document("water", "same ID, changed body"),
            external_document("water-copy", " water   care "),
            external_document("leaf", "잎 관리"),
            external_document("leaf-copy", unicodedata.normalize("NFD", "잎 관리")),
            external_document("soil", "soil"),
            external_document("exceeds-limit", "extra"),
        ]
        result = self.retrieve(top_k=3)
        self.assertEqual([e.chunk.chunk_id for e in result], ["plant-1", "water", "leaf", "soil"])
        self.assertEqual([e.number for e in result], [1, 2, 3, 4])
        self.assertTrue(all(e.chunk.item_id == "plant-1" for e in result))

    def test_empty_external_search_still_returns_metadata(self):
        for search_type in ("similarity", "mmr"):
            with self.subTest(search_type=search_type):
                result = self.retrieve(search_type=search_type)
                self.assertEqual(len(result), 1)
                self.assertEqual(result[0].chunk.text, self.item_text)

    def test_zero_top_k_does_not_run_query_embedding_or_external_search(self):
        for search_type in ("similarity", "mmr"):
            with self.subTest(search_type=search_type):
                self.assertEqual(len(self.retrieve(search_type=search_type, top_k=0)), 1)
        self.documents.similarity_search.assert_not_called()
        self.documents.max_marginal_relevance_search.assert_not_called()

    def test_missing_metadata_stops_before_external_search(self):
        self.items.get.return_value = {"ids": [], "documents": [], "metadatas": []}
        with self.assertRaisesRegex(LookupError, "RAG1"):
            self.retrieve()
        self.documents.similarity_search.assert_not_called()

    def test_wrong_item_metadata_is_rejected(self):
        self.items.get.return_value["metadatas"][0]["item_id"] = "plant-2"
        with self.assertRaises(ValueError):
            self.retrieve()
        self.documents.similarity_search.assert_not_called()

    def test_invalid_input_and_options_fail_before_creating_stores(self):
        invalid = [
            (" ", "question", {}), ("plant-1", "", {}), (None, "question", {}),
            ("plant-1", "question", None), ("plant-1", "question", {"retrieval": []}),
        ]
        for options in (
            {"search_type": "unknown"}, {"search_type": []},
            {"top_k": -1}, {"top_k": True}, {"top_k": 1.5},
            {"search_type": "mmr", "fetch_k": 2},
            {"search_type": "mmr", "fetch_k": True},
            {"search_type": "mmr", "lambda_mult": float("nan")},
            {"search_type": "mmr", "lambda_mult": float("inf")},
            {"search_type": "mmr", "lambda_mult": -0.1},
            {"search_type": "mmr", "lambda_mult": 1.1},
            {"search_type": "mmr", "lambda_mult": True},
        ):
            invalid.append(("plant-1", "question", {"retrieval": options}))
        with patch("src.rag.retrieval.create_stores") as create:
            for args in invalid:
                with self.subTest(args=args), self.assertRaises(ValueError):
                    retrieve_evidence(*args)
            create.assert_not_called()

    def test_bad_external_metadata_is_not_returned_as_valid_evidence(self):
        for field, value in (
            ("source_type", "unknown"), ("source_title", ""), ("source_uri", None),
            ("chunk_id", ""), ("document_id", ""), ("page", 0), ("page", True),
            ("chunk_index", -1), ("chunk_index", True), ("query", None),
        ):
            document = external_document()
            document.metadata[field] = value
            self.documents.similarity_search.return_value = [document]
            with self.subTest(field=field, value=value), self.assertRaises(ValueError):
                self.retrieve()

    def test_supplied_stores_are_reused_and_default_factory_is_available(self):
        with patch("src.rag.retrieval.create_stores", return_value=self.stores) as create:
            self.retrieve()
            create.assert_not_called()
            retrieve_evidence("plant-1", "question", {})
            create.assert_called_once_with({})

    def test_search_failure_is_not_reported_as_an_empty_success(self):
        self.documents.similarity_search.side_effect = RuntimeError("embedding unavailable")
        with self.assertRaisesRegex(RuntimeError, "embedding unavailable"):
            self.retrieve()


HAS_CHROMA = all(importlib.util.find_spec(name) is not None
                 for name in ("chromadb", "langchain_chroma", "langchain_core"))


@unittest.skipUnless(HAS_CHROMA, "Chroma/LangChain packages are not installed")
class RetrievalIntegrationTests(unittest.TestCase):
    def test_real_chroma_indexing_similarity_mmr_and_metadata_only(self):
        # 별도 프로세스로 DB를 닫은 뒤 임시 폴더를 정리해 Windows 파일 잠금을 피한다.
        script = r'''
import sys
import chromadb
from chromadb.config import Settings
from langchain_chroma import Chroma
from langchain_core.embeddings import Embeddings
from src.models import DomainItem, SourceDocument, SourceRef
from src.rag.retrieval import retrieve_evidence
from src.vectorstore.chunking import split_document
from src.vectorstore.indexing import index_items, index_document_chunks

class OfflineEmbeddings(Embeddings):
    def __init__(self):
        self.query_count = 0
    def embed_documents(self, texts):
        return [[1.0, 0.0] if "water" in text else [0.0, 1.0] for text in texts]
    def embed_query(self, text):
        self.query_count += 1
        return self.embed_documents([text])[0]

embeddings = OfflineEmbeddings()
client = chromadb.PersistentClient(path=sys.argv[1], settings=Settings(anonymized_telemetry=False))
stores = []
for name in ("test_retrieval_items", "test_retrieval_documents"):
    client.get_or_create_collection(name, embedding_function=None,
                                    configuration={"hnsw": {"space": "cosine"}})
    stores.append(Chroma(client=client, collection_name=name, embedding_function=embeddings,
                         create_collection_if_not_exists=False))
stores = tuple(stores)
item_source = SourceRef("item_metadata", "Plant list", "data/raw/items.json")
index_items([DomainItem("plant-1", "Plant", "light", {}, item_source),
             DomainItem("plant-2", "Other plant", "water", {}, item_source)], stores[0], {})
source = SourceRef("pdf", "Guide", "https://example.org/guide.pdf", page=2)
chunks = []
for document_id, item_id, text in (("guide-1", "plant-1", "water   care"),
                                    ("guide-2", "plant-1", "water\ncare"),
                                    ("guide-3", "plant-1", "light leaves"),
                                    ("other", "plant-2", "water")):
    chunks.extend(split_document(SourceDocument(document_id, item_id, text, source,
                                                 "care", "2026-10-21T09:00:00+09:00"), 100, 0))
index_document_chunks(chunks, stores[1])
for mode in ("similarity", "mmr"):
    settings = {"retrieval": {"search_type": mode, "top_k": 5, "fetch_k": 10}}
    result = retrieve_evidence("plant-1", "water", settings, stores=stores)
    assert [e.number for e in result] == [1, 2, 3], result
    assert result[0].chunk.chunk_id == "plant-1"
    assert result[0].chunk.source == item_source
    assert all(e.chunk.item_id == "plant-1" for e in result)
    assert {" ".join(e.chunk.text.split()) for e in result[1:]} == {"water care", "light leaves"}
    assert all(e.chunk.source == source for e in result[1:])
    assert all(e.chunk in chunks for e in result[1:])
before = embeddings.query_count
assert len(retrieve_evidence("plant-1", "water", {"retrieval": {"top_k": 0}}, stores=stores)) == 1
assert embeddings.query_count == before
try:
    retrieve_evidence("missing", "water", {}, stores=stores)
except LookupError:
    pass
else:
    raise AssertionError("Missing item must require indexing")
assert embeddings.query_count == before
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
