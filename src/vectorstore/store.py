"""RAG1/RAG2가 사용할 임베딩 클라이언트와 Chroma 저장소를 준비한다.

이 파일은 연결 준비를 담당한다. 실제 식물 텍스트와 문서 청크를 넣는 작업은
indexing.py에서 구현한다. 반환받은 저장소는 색인과 질문 검색에 함께 사용하고,
화면에서는 매번 새로 만들지 말고 자원으로 재사용한다.
"""

from __future__ import annotations

import os
from pathlib import Path
from typing import TYPE_CHECKING
from urllib.parse import urlsplit

from src.config import load_environment, project_path

if TYPE_CHECKING:
    from langchain_chroma import Chroma


# 임베딩 모델 비교: 아래 차원 수는 기본 설정이며, 차원이 크다고 항상 더 정확하지는 않다.
#
# [API로 사용하는 모델: 현재 코드에서 연결하는 방식]
# - text-embedding-3-small: 기본 1536차원. large보다 API 비용이 낮고 벡터도 작아서
#   초기 검색 기능을 구현하고 성능을 비교하기 위한 기본값으로 사용한다.
# - text-embedding-3-large: 기본 3072차원. 다국어 검색 품질을 비교할 후보이다.
#   small보다 API 비용과 벡터 저장 공간이 더 필요하며 실제 한국어 자료로 비교해야 한다.
# - API 모델은 로컬 GPU 없이 사용할 수 있지만 네트워크와 해당 서비스의 API 키가 필요하다.
#   OpenAI의 모델 목록과 GMS에서 실제 허용하는 모델 목록은 다를 수 있다.
#   출처: https://developers.openai.com/api/docs/guides/embeddings
#
# [로컬 실행을 검토할 수 있는 모델: 아래 이름만 .env에 넣으면 연결되는 것은 아님]
# - BAAI/bge-m3: 다국어 지원, dense 벡터 1024차원, 최대 입력 8192토큰.
#   긴 입력을 처리할 수 있지만 모델 다운로드와 로컬 메모리·연산 자원이 필요하다.
#   출처: https://huggingface.co/BAAI/bge-m3
# - intfloat/multilingual-e5-base: 다국어 지원, 768차원, 최대 입력 512토큰.
#   문서에는 'passage: ', 질문에는 'query: '를 붙여야 하며 청크 길이에 주의한다.
#   출처: https://huggingface.co/intfloat/multilingual-e5-base
# - 로컬 모델은 Sentence Transformers 등의 별도 임베딩 구현을 연결해야 한다.
#   토큰 수는 글자 수와 다르다. 현재 1000자 청크가 512토큰 이하라는 보장은 없다.
#
# 문서를 저장할 때와 질문을 검색할 때는 같은 임베딩 모델을 사용해야 한다.
# 모델을 바꾸려면 새 컬렉션에 원문을 다시 임베딩한다. 기존 벡터와 섞어 쓰지 않는다.
DEFAULT_EMBEDDING_MODEL = "text-embedding-3-small"
GMS_BASE_URL = "https://gms.ssafy.io/gmsapi/api.openai.com/v1"
OPENAI_BASE_URL = "https://api.openai.com/v1"


def _embedding_settings() -> tuple[str, str, str]:
    """환경변수에서 모델명, API 주소, 해당 서비스의 키를 읽는다."""
    model = os.getenv("EMBEDDING_MODEL", "").strip() or DEFAULT_EMBEDDING_MODEL
    gms_key = os.getenv("gms_key", "").strip()
    openai_key = os.getenv("OPENAI_API_KEY", "").strip()

    # 주소를 생략하면 기존 프로젝트의 gms_key를 우선 사용한다.
    base_url = os.getenv("OPENAI_BASE_URL", "").strip()
    base_url = (base_url or (GMS_BASE_URL if gms_key else OPENAI_BASE_URL)).rstrip("/")
    parsed = urlsplit(base_url)
    if (
        parsed.scheme not in ("http", "https")
        or not parsed.hostname
        or parsed.username is not None
        or parsed.password is not None
        or parsed.query
        or parsed.fragment
    ):
        raise ValueError("OPENAI_BASE_URL에는 인증정보나 쿼리 없는 API 기본 주소를 입력하세요.")

    # GMS 키가 OpenAI 또는 다른 주소로 잘못 전달되지 않도록 목적지별로 선택한다.
    if parsed.hostname == "gms.ssafy.io":
        api_key, key_name = gms_key, "gms_key"
    else:
        api_key, key_name = openai_key, "OPENAI_API_KEY"
    if not api_key:
        raise ValueError(f"API 연결에 필요한 {key_name}를 .env 또는 환경변수에 설정하세요.")

    if model in {"BAAI/bge-m3", "intfloat/multilingual-e5-base"}:
        raise ValueError("이 모델은 로컬 임베딩 구현을 먼저 연결해야 합니다. 상단 주석을 확인하세요.")
    return model, base_url, api_key


def _store_settings(settings: dict) -> tuple[Path, str, str]:
    """DB 저장 경로와 서로 다른 두 컬렉션 이름을 확인한다."""
    try:
        directory = settings["paths"]["vector_store"]
        item_name = settings["collections"]["items"]
        document_name = settings["collections"]["documents"]
    except (KeyError, TypeError) as exc:
        raise ValueError("settings.json의 paths.vector_store와 collections 설정이 필요합니다.") from exc

    for name, value in (
        ("paths.vector_store", directory),
        ("collections.items", item_name),
        ("collections.documents", document_name),
    ):
        if not isinstance(value, str) or not value.strip():
            raise ValueError(f"settings.json의 {name}는 비어 있지 않은 문자열이어야 합니다.")
    item_name, document_name = item_name.strip(), document_name.strip()
    if item_name == document_name:
        raise ValueError("RAG1과 RAG2의 컬렉션 이름은 서로 달라야 합니다.")

    return project_path(directory.strip()).resolve(), item_name, document_name


def _check_embedding_identity(name: str, metadata: dict | None, expected: dict) -> None:
    """기존 컬렉션에 다른 모델의 벡터가 섞이지 않도록 확인한다."""
    metadata = metadata or {}
    if any(metadata.get(key) != value for key, value in expected.items()):
        raise ValueError(
            f"컬렉션 '{name}'의 임베딩 설정이 현재 설정과 다르거나 기록되어 있지 않습니다. "
            "collections에 새 이름을 지정하고 원문을 다시 색인하세요."
        )


def create_stores(settings: dict) -> tuple[Chroma, Chroma]:
    """설정과 .env를 읽고 (RAG1 저장소, RAG2 저장소)를 반환한다.

    컬렉션이 있으면 그대로 열고, 없으면 만든다. 생성만으로 임베딩 API를 호출하지
    않으며 키의 유효성이나 모델 접근 권한을 확인하지는 않는다.
    """
    # 1. JSON 설정을 확인하고 .env를 읽는다. 기존 환경변수는 덮어쓰지 않는다.
    persist_directory, item_name, document_name = _store_settings(settings)
    load_environment()
    model_name, base_url, api_key = _embedding_settings()

    # 이 파일을 import하는 것만으로 DB 연결이나 모델 준비가 실행되지는 않는다.
    try:
        import chromadb
        from chromadb.config import Settings
        from langchain_chroma import Chroma
        from langchain_openai import OpenAIEmbeddings
    except ModuleNotFoundError as exc:
        raise ModuleNotFoundError(
            "저장소 라이브러리가 필요합니다. 프로젝트 가상환경에서 "
            "python -m pip install chromadb==1.5.9 langchain-chroma==1.1.0 "
            "langchain-openai==1.4.3 명령으로 설치하세요."
        ) from exc

    # 2. RAG1과 RAG2가 함께 사용할 임베딩 클라이언트를 하나 만든다.
    # 실제 API 호출은 나중에 add_texts(), similarity_search() 등을 실행할 때 발생한다.
    embeddings = OpenAIEmbeddings(
        model=model_name,
        api_key=api_key,
        base_url=base_url,
        request_timeout=30,
        max_retries=2,
        chunk_size=64,  # API 한 번에 보낼 텍스트 수. 문서 청킹의 글자 수와는 별개다.
        # 청킹은 chunking.py에서 수행하고 API에는 토큰 ID 대신 원문 문자열을 보낸다.
        # 모델의 최대 입력 토큰을 넘는 청크는 색인 전에 길이를 조정해야 한다.
        check_embedding_ctx_length=False,
    )

    # 3. 프로젝트 기준 경로에 저장한다. 프로그램이 종료되어도 DB 파일은 남는다.
    client = chromadb.PersistentClient(
        path=str(persist_directory),
        settings=Settings(anonymized_telemetry=False),
    )

    # 모델과 API 주소만 기록한다. API 키는 컬렉션 메타데이터에 저장하지 않는다.
    identity = {"embedding_model": model_name, "embedding_base_url": base_url}
    stores: list[Chroma] = []
    for collection_name in (item_name, document_name):
        # 4. 물리적으로 같은 DB 안에 역할이 다른 두 컬렉션을 만든다.
        # Chroma의 기본 로컬 임베딩은 끄고 위에서 만든 클라이언트를 사용한다.
        collection = client.get_or_create_collection(
            name=collection_name,
            embedding_function=None,
            metadata=identity,
            configuration={"hnsw": {"space": "cosine"}},
        )
        # get_or_create는 기존 메타데이터를 덮어쓰지 않으므로 모델 변경을 감지할 수 있다.
        _check_embedding_identity(collection_name, collection.metadata, identity)

        stores.append(
            Chroma(
                client=client,
                collection_name=collection_name,
                embedding_function=embeddings,
                create_collection_if_not_exists=False,
            )
        )

    # 첫 번째는 식물 메타데이터, 두 번째는 외부 문서 청크용 저장소다.
    return stores[0], stores[1]


if __name__ == "__main__":
    from src.config import load_settings

    settings = load_settings()
    try:
        item_store, document_store = create_stores(settings)
    except (ValueError, ModuleNotFoundError) as exc:
        raise SystemExit(str(exc)) from None

    print(f"DB 저장 위치: {project_path(settings['paths']['vector_store']).resolve()}")
    print(f"RAG1 컬렉션 준비: {settings['collections']['items']}")
    print(f"RAG2 컬렉션 준비: {settings['collections']['documents']}")
    print("저장소 준비 완료. 실제 임베딩 API 호출과 데이터 색인은 아직 실행하지 않았습니다.")
