"""BGE-M3 경로의 데이터 보존/길이 제한/컬렉션 분리. 모델 다운로드 없이 실행한다."""

import copy
from contextlib import redirect_stdout
import io
import json
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

from src.models import SourceDocument, SourceRef
from src.vectorstore import chunking_bge_m3, store_bge_m3
from src.vectorstore.chunking import split_document as split_by_characters


def sample_document(text="햇빛: 밝은 간접광\n물주기 | 흙이 마르면 물을 주세요. 🌿", page=3):
    return SourceDocument(
        document_id="doc:1", item_id="plant-0001", content=text,
        source=SourceRef("pdf", "식물 관리.pdf", "https://example.com/plant", page=page),
        query="", collected_at="2026-10-20T00:00:00+09:00",
    )


def settings_for(directory):
    return {
        "paths": {"vector_store": str(directory)},
        "collections": {"items": "item_metadata", "documents": "external_documents"},
        "chunking": {"chunk_size": 1000, "chunk_overlap": 200},
    }


class BgeChunkingTests(unittest.TestCase):
    def test_korean_text_overlap_ids_page_and_source_are_preserved(self):
        document = sample_document()
        tokenizer = Mock()
        tokenizer.encode.side_effect = lambda text, **kwargs: [0] * (len(text) * 2 + 2)
        chunks = chunking_bge_m3.split_document(document, 16, 4, tokenizer=tokenizer)
        self.assertEqual(chunks, split_by_characters(document, 16, 4))
        restored = chunks[0].text + "".join(chunk.text[4:] for chunk in chunks[1:])
        self.assertEqual(restored, document.content)
        self.assertTrue(all(chunk.source.page == 3 for chunk in chunks))
        for call in tokenizer.encode.call_args_list:
            self.assertNotIn("\n", call.args[0])
            self.assertTrue(call.kwargs["add_special_tokens"])
            self.assertFalse(call.kwargs["truncation"])

    def test_token_limit_counts_special_tokens_and_rejects_without_truncation(self):
        # 가짜 토크나이저: 글자 하나당 2토큰 + 특수 토큰 2개.
        tokenizer = Mock()
        tokenizer.encode.side_effect = lambda text, **kwargs: [0] * (len(text) * 2 + 2)
        exact = sample_document("가" * 4095)
        self.assertEqual(len(chunking_bge_m3.split_document(exact, 10000, 0, tokenizer=tokenizer)), 1)
        with self.assertRaisesRegex(ValueError, "8194토큰"):
            chunking_bge_m3.split_document(sample_document("가" * 4096), 10000, 0, tokenizer=tokenizer)

    def test_blank_page_does_not_download_tokenizer(self):
        with patch.object(chunking_bge_m3, "load_tokenizer") as load:
            self.assertEqual(chunking_bge_m3.split_document(sample_document(" \n "), 10, 2), [])
            load.assert_not_called()

    def test_main_keeps_old_output_and_writes_separate_json(self):
        with TemporaryDirectory() as temporary:
            root = Path(temporary)
            old_output = root / "pdf_chunks.json"
            old_output.write_text("existing API chunks", encoding="utf-8")
            settings = {"paths": {"processed_documents": str(root)}}
            chunks = split_by_characters(sample_document(), 1000, 200)
            with patch.object(chunking_bge_m3, "load_settings", return_value=settings), patch.object(
                chunking_bge_m3, "load_pdf_chunks", return_value=chunks
            ), redirect_stdout(io.StringIO()):
                chunking_bge_m3.main()
            self.assertEqual(old_output.read_text(encoding="utf-8"), "existing API chunks")
            saved = json.loads((root / "pdf_chunks_bge_m3.json").read_text(encoding="utf-8"))
            self.assertEqual(saved[0]["text"], chunks[0].text)
            self.assertEqual(saved[0]["source"]["page"], 3)


class BgeStoreTests(unittest.TestCase):
    def test_gpu_required_before_model_download(self):
        torch = SimpleNamespace(cuda=SimpleNamespace(is_available=lambda: False))
        factory = Mock()
        with patch.dict(sys.modules, {
            "torch": torch, "langchain_huggingface": SimpleNamespace(HuggingFaceEmbeddings=factory),
        }), self.assertRaisesRegex(RuntimeError, "GPU"):
            store_bge_m3.create_embeddings()
        factory.assert_not_called()

    def test_collections_share_local_model_and_reject_changed_identity(self):
        original_metadata = {"embedding_model": "old-api-model"}
        collections = {"item_metadata": SimpleNamespace(metadata=dict(original_metadata))}

        def get_or_create(**kwargs):
            return collections.setdefault(kwargs["name"], SimpleNamespace(metadata=dict(kwargs["metadata"])))

        client = SimpleNamespace(get_or_create_collection=Mock(side_effect=get_or_create))
        embeddings = object()
        hf_factory = Mock(return_value=embeddings)
        chroma_factory = Mock(side_effect=lambda **kwargs: SimpleNamespace(
            embeddings=kwargs["embedding_function"], name=kwargs["collection_name"],
        ))
        modules = {
            "torch": SimpleNamespace(cuda=SimpleNamespace(
                is_available=lambda: True, get_device_name=lambda index: "Test GPU",
            )),
            "langchain_huggingface": SimpleNamespace(HuggingFaceEmbeddings=hf_factory),
            "chromadb": SimpleNamespace(PersistentClient=Mock(return_value=client)),
            "chromadb.config": SimpleNamespace(Settings=lambda **kwargs: kwargs),
            "langchain_chroma": SimpleNamespace(Chroma=chroma_factory),
        }
        settings = settings_for("storage/test-bge-m3")
        before = copy.deepcopy(settings)
        with patch.dict(sys.modules, modules), patch(
            "src.vectorstore.store._embedding_settings", side_effect=AssertionError("API settings used")
        ):
            items, documents = store_bge_m3.create_stores(settings)
            self.assertIs(items.embeddings, documents.embeddings)
            self.assertEqual(items.name, "item_metadata_bge_m3")
            self.assertEqual(documents.name, "external_documents_bge_m3")
            self.assertEqual(collections["item_metadata"].metadata, original_metadata)
            self.assertEqual(settings, before)
            options = hf_factory.call_args.kwargs
            self.assertEqual(options["model_kwargs"]["device"], "cuda")
            self.assertEqual(options["model_kwargs"]["revision"], store_bge_m3.MODEL_REVISION)
            self.assertTrue(options["encode_kwargs"]["normalize_embeddings"])
            self.assertTrue(options["query_encode_kwargs"]["normalize_embeddings"])

            collections[documents.name].metadata["embedding_revision"] = "different-revision"
            with self.assertRaises(ValueError):
                store_bge_m3.create_stores(settings)
            self.assertEqual(collections[documents.name].metadata["embedding_revision"], "different-revision")


class BgeIndexCommandTests(unittest.TestCase):
    def test_rag2_routes_all_page_chunks_to_local_store(self):
        from scripts import index_documents

        chunks = [
            *split_by_characters(sample_document(page=1), 1000, 200),
            *split_by_characters(sample_document(page=3), 1000, 200),
        ]
        store = Mock()
        store.get.side_effect = [{"ids": []}, {"ids": [chunk.chunk_id for chunk in chunks]}]
        with patch.object(index_documents, "load_settings", return_value=settings_for("storage/test")), patch.object(
            chunking_bge_m3, "load_pdf_chunks", return_value=chunks
        ), patch.object(store_bge_m3, "create_stores", return_value=(Mock(), store)), patch.object(
            index_documents, "create_stores", side_effect=AssertionError("API store used")
        ), patch.object(index_documents, "index_document_chunks", return_value=2) as index, redirect_stdout(io.StringIO()):
            self.assertEqual(index_documents.run(embedding_backend="bge-m3"), 2)
            index.assert_called_once_with(chunks, store)

    def test_rag2_dry_run_does_not_load_embedding_model_or_open_store(self):
        from scripts import index_documents

        chunks = split_by_characters(sample_document(), 1000, 200)
        with patch.object(index_documents, "load_settings", return_value=settings_for("storage/test")), patch.object(
            chunking_bge_m3, "load_pdf_chunks", return_value=chunks
        ), patch.object(store_bge_m3, "create_stores", side_effect=AssertionError("GPU model loaded")), patch.object(
            index_documents, "create_stores", side_effect=AssertionError("API store used")
        ), redirect_stdout(io.StringIO()):
            self.assertEqual(index_documents.run(embedding_backend="bge-m3", dry_run=True), len(chunks))

    def test_rag1_routes_items_to_local_store(self):
        from scripts import index_items

        items = [Mock()]
        domain = {"minimum_items": 1}
        settings = settings_for("storage/test")
        settings["paths"]["items"] = "data/raw/items.json"
        store = Mock()
        store.get.side_effect = [{"ids": []}, {"ids": ["plant-0001"]}]
        with patch.object(index_items, "load_settings", return_value=settings), patch.object(
            index_items, "load_domain", return_value=domain
        ), patch.object(index_items, "load_items", return_value=items), patch.object(
            store_bge_m3, "create_stores", return_value=(store, Mock())
        ), patch.object(index_items, "create_stores", side_effect=AssertionError("API store used")), patch.object(
            index_items, "index_items", return_value=1
        ) as index, redirect_stdout(io.StringIO()):
            self.assertEqual(index_items.run(embedding_backend="bge-m3"), 1)
            index.assert_called_once_with(items, store, domain)


if __name__ == "__main__":
    unittest.main()
