"""intfloat/multilingual-e5-base를 로컬 NVIDIA GPU에서 실행하는 저장소.

실행: python -m src.vectorstore.store_e5_base
문서는 'passage: ', 질문은 'query: '를 붙여 임베딩한다. 저장 본문에는 붙이지 않는다.
모델 가중치는 첫 실행에 다운로드하며, GMS/OpenAI 키는 사용하지 않는다.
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
    from transformers import PreTrainedTokenizerBase


MODEL_NAME = "intfloat/multilingual-e5-base"
# 공식 모델의 평가에 사용된 리비전. 모델/토크나이저를 같은 스냅샷으로 고정한다.
# https://huggingface.co/intfloat/multilingual-e5-base/tree/d13f1b27baf31030b7fd040960d60d909913633f
MODEL_REVISION = "d13f1b27baf31030b7fd040960d60d909913633f"
EMBEDDING_DIMENSION = 768
MAX_INPUT_TOKENS = 512  # passage:/query: 접두사와 특수 토큰까지 포함
DOCUMENT_PREFIX = "passage: "
QUERY_PREFIX = "query: "
DEFAULT_BATCH_SIZE = 8
COLLECTION_SUFFIX = "_e5_base"


def load_tokenizer() -> PreTrainedTokenizerBase:
    """청킹용 토크나이저만 준비한다. GPU나 모델 가중치는 필요하지 않다."""
    try:
        from transformers import AutoTokenizer
    except ModuleNotFoundError as exc:
        raise ModuleNotFoundError(
            "E5 토크나이저가 필요합니다. docs/e5_base.md의 설치 순서를 확인하세요."
        ) from exc
    return AutoTokenizer.from_pretrained(
        MODEL_NAME, revision=MODEL_REVISION,
        cache_dir=str(project_path("storage/models")), use_fast=True, trust_remote_code=False,
    )


def input_token_count(
    text: str, tokenizer: PreTrainedTokenizerBase, *, prefix: str = DOCUMENT_PREFIX,
) -> int:
    """실제로 임베딩할 접두사 + 본문의 토큰 수를 센다. 본문을 자르지 않는다."""
    if not isinstance(text, str):
        raise ValueError("임베딩할 본문은 문자열이어야 합니다.")
    # HuggingFaceEmbeddings의 줄바꿈 처리와 동일하게 계산한다.
    return len(tokenizer.encode(
        prefix + text.replace("\n", " "), add_special_tokens=True, truncation=False,
    ))


def collection_names(settings: dict) -> tuple[str, str]:
    _, item_name, document_name = _store_settings(settings)
    return item_name + COLLECTION_SUFFIX, document_name + COLLECTION_SUFFIX


def create_embeddings(*, batch_size: int = DEFAULT_BATCH_SIZE) -> HuggingFaceEmbeddings:
    if type(batch_size) is not int or batch_size < 1:
        raise ValueError("batch_size는 1 이상의 정수여야 합니다.")
    try:
        import torch
    except ModuleNotFoundError as exc:
        raise ModuleNotFoundError(
            "CUDA 지원 PyTorch를 먼저 설치하세요. docs/e5_base.md를 확인하세요."
        ) from exc
    if not torch.cuda.is_available():
        raise RuntimeError("PyTorch가 NVIDIA GPU를 사용할 수 없습니다. CUDA 지원 설치와 드라이버를 확인하세요.")
    try:
        from langchain_huggingface import HuggingFaceEmbeddings
    except ModuleNotFoundError as exc:
        raise ModuleNotFoundError(
            "python -m pip install -r requirements-e5-base.txt 명령으로 로컬 임베딩 패키지를 설치하세요."
        ) from exc

    # 필요한 시점에 클래스를 정의하므로 모듈 import만으로 GPU 패키지를 불러오지 않는다.
    class LengthCheckedE5Embeddings(HuggingFaceEmbeddings):
        def _check_inputs(self, texts: list[str], prefix: str) -> None:
            for index, text in enumerate(texts):
                if not isinstance(text, str) or not text.strip():
                    raise ValueError(f"임베딩 입력 {index + 1}번이 비어 있거나 문자열이 아닙니다.")
                # 고정된 langchain-huggingface 1.2.2의 SentenceTransformer 객체를 재사용한다.
                count = input_token_count(text, self._client.tokenizer, prefix=prefix)
                if count > MAX_INPUT_TOKENS:
                    raise ValueError(
                        f"E5 입력 {index + 1}번이 접두사 포함 {count}토큰으로 "
                        f"{MAX_INPUT_TOKENS}토큰을 초과합니다. PDF는 chunking_e5_base로 "
                        "나누고, RAG1 검색 텍스트나 질문은 길이를 줄이세요."
                    )

        def embed_documents(self, texts: list[str]) -> list[list[float]]:
            self._check_inputs(texts, DOCUMENT_PREFIX)
            return super().embed_documents(texts) if texts else []

        def embed_query(self, text: str) -> list[float]:
            self._check_inputs([text], QUERY_PREFIX)
            return super().embed_query(text)

    logging.getLogger(__name__).info(
        "E5-base 모델 준비: %s / GPU: %s (첫 실행 시 모델 다운로드)",
        MODEL_NAME, torch.cuda.get_device_name(0),
    )
    # prompt는 임베딩 계산에만 붙는다. Chroma에 저장하는 원문/메타데이터는 그대로다.
    # SentenceTransformer가 모델 설정에 있는 mean pooling을 적용한다.
    return LengthCheckedE5Embeddings(
        model_name=MODEL_NAME,
        cache_folder=str(project_path("storage/models")),
        model_kwargs={"device": "cuda", "revision": MODEL_REVISION, "trust_remote_code": False},
        encode_kwargs={"batch_size": batch_size, "normalize_embeddings": True, "prompt": DOCUMENT_PREFIX},
        query_encode_kwargs={"batch_size": 1, "normalize_embeddings": True, "prompt": QUERY_PREFIX},
        show_progress=True,
    )


def create_stores(settings: dict, *, batch_size: int = DEFAULT_BATCH_SIZE) -> tuple[Chroma, Chroma]:
    """RAG1/RAG2가 하나의 E5 모델을 공유하는 별도 컬렉션을 반환한다."""
    persist_directory, _, _ = _store_settings(settings)
    try:
        import chromadb
        from chromadb.config import Settings
        from langchain_chroma import Chroma
    except ModuleNotFoundError as exc:
        raise ModuleNotFoundError(
            "python -m pip install -r requirements-e5-base.txt 명령으로 저장소 패키지를 설치하세요."
        ) from exc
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
        "embedding_document_prefix": DOCUMENT_PREFIX,
        "embedding_query_prefix": QUERY_PREFIX,
        "embedding_max_tokens": MAX_INPUT_TOKENS,
    }
    stores: list[Chroma] = []
    for name in collection_names(settings):
        collection = client.get_or_create_collection(
            name=name, embedding_function=None, metadata=identity,
            configuration={"hnsw": {"space": "cosine"}},
        )
        _check_embedding_identity(name, collection.metadata, identity)
        stores.append(Chroma(
            client=client, collection_name=name, embedding_function=embeddings,
            create_collection_if_not_exists=False,
        ))
    return stores[0], stores[1]


def main() -> None:
    from src.config import load_settings

    logging.basicConfig(level=logging.INFO, format="%(message)s")
    settings = load_settings()
    try:
        item_store, _ = create_stores(settings)
        # 질문/문서 두 경로를 실행해 서로 다른 접두사로 GPU 추론되는지 확인한다.
        vectors = [
            item_store.embeddings.embed_query("물을 얼마나 자주 줘야 하나요?"),
            *item_store.embeddings.embed_documents(["흙 표면이 마르면 물을 충분히 주세요."]),
        ]
        for vector in vectors:
            if len(vector) != EMBEDDING_DIMENSION or not all(math.isfinite(value) for value in vector):
                raise RuntimeError("E5의 768차원 벡터를 정상적으로 얻지 못했습니다.")
            if not math.isclose(sum(value * value for value in vector), 1.0, abs_tol=0.01):
                raise RuntimeError("E5 벡터 정규화 결과를 확인하세요.")
    except (OSError, ValueError, RuntimeError, ImportError) as exc:
        raise SystemExit(f"E5-base 준비 실패: {exc}") from None
    print(f"문서/질문 GPU 임베딩 확인: {EMBEDDING_DIMENSION}차원")
    print(f"RAG1 / RAG2 컬렉션: {' / '.join(collection_names(settings))}")
    print("저장소 준비 완료. 색인 명령에는 --embedding-backend e5-base를 지정하세요.")


if __name__ == "__main__":
    main()
