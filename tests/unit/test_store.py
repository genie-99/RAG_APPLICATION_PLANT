"""설정 검증과 저장소 재사용을 확인한다. 외부 API는 호출하지 않는다.

실행: python -m unittest discover -s tests/unit -p test_store.py -v
Chroma 연동 테스트는 해당 라이브러리가 설치된 환경에서 실행된다.
"""

import importlib.util
import os
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from src.vectorstore.store import (
    DEFAULT_EMBEDDING_MODEL,
    GMS_BASE_URL,
    OPENAI_BASE_URL,
    _check_embedding_identity,
    _embedding_settings,
    _store_settings,
)


class StoreSettingsTests(unittest.TestCase):
    def test_existing_gms_key_and_blank_model_use_project_defaults(self):
        with patch.dict(os.environ, {"gms_key": "test-gms-key", "EMBEDDING_MODEL": " "}, clear=True):
            self.assertEqual(
                _embedding_settings(),
                (DEFAULT_EMBEDDING_MODEL, GMS_BASE_URL, "test-gms-key"),
            )

    def test_direct_openai_url_does_not_receive_gms_key(self):
        environment = {
            "gms_key": "test-gms-key",
            "OPENAI_API_KEY": "test-openai-key",
            "OPENAI_BASE_URL": OPENAI_BASE_URL + "/",
        }
        with patch.dict(os.environ, environment, clear=True):
            self.assertEqual(_embedding_settings()[1:], (OPENAI_BASE_URL, "test-openai-key"))

    def test_missing_key_for_selected_service_is_rejected(self):
        for environment, key_name in (
            ({"gms_key": "test-gms-key", "OPENAI_BASE_URL": OPENAI_BASE_URL}, "OPENAI_API_KEY"),
            ({"OPENAI_API_KEY": "test-openai-key", "OPENAI_BASE_URL": GMS_BASE_URL}, "gms_key"),
        ):
            with self.subTest(key_name=key_name), patch.dict(os.environ, environment, clear=True):
                with self.assertRaisesRegex(ValueError, key_name):
                    _embedding_settings()

    def test_credentials_in_url_are_not_accepted_as_collection_metadata(self):
        for address in ("https://name:secret@example.com/v1", "https://example.com/v1?key=secret"):
            with self.subTest(address=address), patch.dict(
                os.environ, {"OPENAI_API_KEY": "test-key", "OPENAI_BASE_URL": address}, clear=True
            ):
                with self.assertRaises(ValueError) as error:
                    _embedding_settings()
                self.assertNotIn("secret", str(error.exception))

    def test_local_model_requires_a_local_adapter(self):
        with patch.dict(
            os.environ, {"gms_key": "test-key", "EMBEDDING_MODEL": "BAAI/bge-m3"}, clear=True
        ):
            with self.assertRaises(ValueError):
                _embedding_settings()

    def test_rag_collections_cannot_share_a_name(self):
        settings = {
            "paths": {"vector_store": "storage/chroma"},
            "collections": {"items": "same_collection", "documents": "same_collection"},
        }
        with self.assertRaises(ValueError):
            _store_settings(settings)

    def test_db_path_is_resolved_from_project_not_working_directory(self):
        settings = {
            "paths": {"vector_store": "storage/chroma"},
            "collections": {"items": "item_metadata", "documents": "external_documents"},
        }
        expected = Path(__file__).resolve().parents[2] / "storage" / "chroma"
        old_directory = Path.cwd()
        with TemporaryDirectory() as temporary:
            try:
                os.chdir(temporary)
                self.assertEqual(_store_settings(settings)[0], expected)
            finally:
                os.chdir(old_directory)

    def test_changed_or_unknown_embedding_identity_is_rejected(self):
        expected = {"embedding_model": "model-a", "embedding_base_url": GMS_BASE_URL}
        _check_embedding_identity("items", dict(expected), expected)
        for old in (
            None,
            {},
            {**expected, "embedding_model": "model-b"},
            {**expected, "embedding_base_url": OPENAI_BASE_URL},
        ):
            with self.subTest(old=old), self.assertRaises(ValueError):
                _check_embedding_identity("items", old, expected)


HAS_VECTOR_PACKAGES = all(
    importlib.util.find_spec(name) is not None
    for name in ("chromadb", "langchain_chroma", "langchain_openai")
)


@unittest.skipUnless(HAS_VECTOR_PACKAGES, "Chroma/LangChain packages are not installed")
class StoreIntegrationTests(unittest.TestCase):
    def test_separate_persistent_collections_reopen_and_reject_model_change(self):
        # 별도 프로세스에서 저장/재개방한다. 실제 재시작 후 데이터 보존을 확인하고,
        # Windows에서도 프로세스 종료 후 임시 DB 파일을 정리할 수 있다.
        script = r'''
import os
import sys
from unittest.mock import patch
from langchain_core.embeddings import Embeddings
from src.vectorstore.store import create_stores, GMS_BASE_URL

class OfflineEmbeddings(Embeddings):
    def __init__(self, **kwargs):
        pass

    def embed_documents(self, texts):
        return [[1.0, 0.0] if "water" in text else [0.0, 1.0] for text in texts]

    def embed_query(self, text):
        return self.embed_documents([text])[0]

settings = {
    "paths": {"vector_store": sys.argv[1]},
    "collections": {"items": "test_items", "documents": "test_documents"},
}
with patch.dict(os.environ, {
    "gms_key": "test-key",
    "OPENAI_BASE_URL": GMS_BASE_URL,
    "EMBEDDING_MODEL": "test-model-a",
}), patch("src.vectorstore.store.load_environment"), patch(
    "langchain_openai.OpenAIEmbeddings", OfflineEmbeddings
):
    items, documents = create_stores(settings)
    assert items.embeddings is documents.embeddings
    if sys.argv[2] == "write":
        items.add_texts(["water plant metadata"], ids=["plant-1"])
        documents.add_texts(["water care guide"], ids=["doc-1"])
    else:
        assert items.get()["ids"] == ["plant-1"]
        assert documents.get()["ids"] == ["doc-1"]
        assert documents.similarity_search("water", k=1)[0].page_content == "water care guide"
        os.environ["EMBEDDING_MODEL"] = "test-model-b"
        try:
            create_stores(settings)
        except ValueError:
            pass
        else:
            raise AssertionError("Changing the embedding model must be rejected")
        assert items.get()["ids"] == ["plant-1"]
        assert documents.get()["ids"] == ["doc-1"]
'''
        with TemporaryDirectory() as temporary:
            for mode in ("write", "read"):
                result = subprocess.run(
                    [sys.executable, "-B", "-X", "utf8", "-c", script, temporary, mode],
                    cwd=Path(__file__).resolve().parents[2],
                    capture_output=True,
                    text=True,
                    encoding="utf-8",
                    timeout=60,
                )
                self.assertEqual(result.returncode, 0, result.stderr)
            self.assertTrue((Path(temporary) / "chroma.sqlite3").is_file())


if __name__ == "__main__":
    unittest.main()
