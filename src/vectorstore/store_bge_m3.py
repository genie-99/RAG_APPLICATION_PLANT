"""BAAI/bge-m3를 로컬 NVIDIA GPU에서 실행하는 RAG1/RAG2 저장소.

실행: python -m src.vectorstore.store_bge_m3
첫 실행은 Hugging Face에서 모델을 다운로드한다. 이후 벡터 계산은 로컬에서 한다.
GMS 키와 OPENAI_API_KEY, EMBEDDING_MODEL은 이 버전에서 사용하지 않는다.
모듈을 import하는 것만으로 모델 다운로드나 GPU/DB 연결을 실행하지 않는다.
"""

from __future__ import annotations

import logging
import math
from typing import TYPE_CHECKING

from src.config import project_path
from src.vectorstore.store import _check_embedding_identity, _store_settings

if TYPE_CHECKING:
    from langchain_chroma import Chroma
    from langchain_huggingface import HuggingFaceEmbeddings


MODEL_NAME = "BAAI/bge-m3"
# 모델과 토크나이저가 항상 같은 버전을 쓰도록 Hugging Face 커밋을 고정한다.
# https://huggingface.co/BAAI/bge-m3/tree/5617a9f61b028005a4858fdac845db406aefb181
MODEL_REVISION = "5617a9f61b028005a4858fdac845db406aefb181"
EMBEDDING_DIMENSION = 1024
MAX_INPUT_TOKENS = 8192  # 시작/끝 특수 토큰을 포함한 모델 입력 한도
DEFAULT_BATCH_SIZE = 8
COLLECTION_SUFFIX = "_bge_m3"


def collection_names(settings: dict) -> tuple[str, str]:
    """기본 컬렉션 이름에 모델 접미사를 붙여 기존 API 벡터와 구분한다."""
    _, item_name, document_name = _store_settings(settings)
    return item_name + COLLECTION_SUFFIX, document_name + COLLECTION_SUFFIX


def create_embeddings(*, batch_size: int = DEFAULT_BATCH_SIZE) -> HuggingFaceEmbeddings:
    """같은 모델 객체로 문서와 질문을 임베딩한다. GPU가 없으면 명확히 중단한다."""
    if type(batch_size) is not int or batch_size < 1:
        raise ValueError("batch_size는 1 이상의 정수여야 합니다.")
    try:
        import torch
    except ModuleNotFoundError as exc:
        raise ModuleNotFoundError(
            "CUDA 지원 PyTorch를 먼저 설치하세요. docs/bge_m3.md의 설치 순서를 확인하세요."
        ) from exc
    if not torch.cuda.is_available():
        raise RuntimeError(
            "PyTorch가 NVIDIA GPU를 사용할 수 없습니다. CUDA 지원 PyTorch와 드라이버를 "
            "확인하세요. RTX 5060 Ti 설치 예시는 docs/bge_m3.md에 있습니다."
        )
    try:
        from langchain_huggingface import HuggingFaceEmbeddings
    except ModuleNotFoundError as exc:
        raise ModuleNotFoundError(
            "로컬 임베딩 라이브러리가 필요합니다. "
            "python -m pip install -r requirements-bge-m3.txt 명령으로 설치하세요."
        ) from exc

    logging.getLogger(__name__).info(
        "BGE-M3 모델 준비: %s / GPU: %s (첫 실행 시 모델 다운로드)",
        MODEL_NAME, torch.cuda.get_device_name(0),
    )
    # 문서와 질문에 동일하게 정규화를 적용한다. BGE-M3는 별도 query: 접두사가 없다.
    # batch_size는 GPU에 한 번에 넣는 텍스트 개수이며 청킹의 글자 수와는 다르다.
    return HuggingFaceEmbeddings(
        model_name=MODEL_NAME,
        cache_folder=str(project_path("storage/models")),
        model_kwargs={"device": "cuda", "revision": MODEL_REVISION, "trust_remote_code": False},
        encode_kwargs={"batch_size": batch_size, "normalize_embeddings": True},
        query_encode_kwargs={"batch_size": 1, "normalize_embeddings": True},
        show_progress=True,
    )


def create_stores(settings: dict, *, batch_size: int = DEFAULT_BATCH_SIZE) -> tuple[Chroma, Chroma]:
    """(RAG1 저장소, RAG2 저장소)를 반환한다. 실제 색인은 indexing.py가 수행한다."""
    persist_directory, _, _ = _store_settings(settings)
    item_name, document_name = collection_names(settings)
    try:
        import chromadb
        from chromadb.config import Settings
        from langchain_chroma import Chroma
    except ModuleNotFoundError as exc:
        raise ModuleNotFoundError(
            "Chroma 라이브러리가 필요합니다. CUDA 지원 PyTorch 설치 후 "
            "python -m pip install -r requirements-bge-m3.txt 명령을 실행하세요."
        ) from exc

    # 두 저장소에서 하나의 모델 객체를 공유해 GPU 메모리에 모델을 두 번 올리지 않는다.
    embeddings = create_embeddings(batch_size=batch_size)
    client = chromadb.PersistentClient(
        path=str(persist_directory), settings=Settings(anonymized_telemetry=False),
    )
    identity = {
        "embedding_provider": "huggingface_local",
        "embedding_model": MODEL_NAME,
        "embedding_revision": MODEL_REVISION,
        "embedding_dimension": EMBEDDING_DIMENSION,
        "embedding_normalized": True,
    }
    stores: list[Chroma] = []
    for name in (item_name, document_name):
        collection = client.get_or_create_collection(
            name=name,
            embedding_function=None,
            metadata=identity,
            configuration={"hnsw": {"space": "cosine"}},
        )
        _check_embedding_identity(name, collection.metadata, identity)
        stores.append(Chroma(
            client=client,
            collection_name=name,
            embedding_function=embeddings,
            create_collection_if_not_exists=False,
        ))
    return stores[0], stores[1]


def main() -> None:
    from src.config import load_settings

    logging.basicConfig(level=logging.INFO, format="%(message)s")
    settings = load_settings()
    try:
        item_store, _ = create_stores(settings)
        # 준비만으로 GPU 계산 성공을 단정하지 않고 문장 하나로 실제 추론을 확인한다.
        vector = item_store.embeddings.embed_query("식물의 물주기와 햇빛 관리 방법")
        if len(vector) != EMBEDDING_DIMENSION or not all(math.isfinite(value) for value in vector):
            raise RuntimeError("BGE-M3의 1024차원 벡터를 정상적으로 얻지 못했습니다.")
        if not math.isclose(sum(value * value for value in vector), 1.0, abs_tol=0.01):
            raise RuntimeError("BGE-M3 벡터 정규화 결과를 확인하세요.")
    except (OSError, ValueError, RuntimeError, ImportError) as exc:
        raise SystemExit(f"BGE-M3 준비 실패: {exc}") from None

    print(f"GPU 임베딩 확인: {len(vector)}차원")
    print(f"RAG1 / RAG2 컬렉션: {' / '.join(collection_names(settings))}")
    print(f"DB 저장 위치: {project_path(settings['paths']['vector_store']).resolve()}")
    print("모델과 저장소 준비 완료. 데이터 색인은 scripts.index_items/index_documents로 실행하세요.")


if __name__ == "__main__":
    main()
