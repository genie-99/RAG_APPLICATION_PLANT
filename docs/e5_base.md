# multilingual-e5-base 로컬 GPU 임베딩

모델은 `intfloat/multilingual-e5-base`다. 저장소는 `src/vectorstore/store_e5_base.py`,
PDF 청킹은 `src/vectorstore/chunking_e5_base.py`에 구현했다.

## E5에 맞춘 처리

- 문서는 `passage: `, 검색 질문은 `query: `를 붙여 임베딩한다. 한국어에도 같은 영어 접두사를 쓴다.
- 모델 설정의 mean pooling과 벡터 정규화를 사용하며 결과는 768차원이다.
- 접두사와 시작/끝 특수 토큰을 포함해 최대 512토큰을 허용한다.
- Chroma와 청크 JSON에는 접두사를 붙이기 전 본문을 저장한다.
- 문서/질문에 같은 모델 버전을 사용하고, 모델·접두사·정규화 설정을 컬렉션에 기록한다.

PDF 청킹은 `settings.json`의 글자 수 설정(기본 1000자/200자 겹침)을 상한으로 사용한다.
E5 토큰 한도를 넘으면 끝 위치를 줄여 더 작은 청크를 자동으로 만든다. 각 청크의 실제 겹침은
설정값과 청크 길이의 절반 중 작은 값이다. 원문을 문자열 그대로 자르므로 줄바꿈·한글·출처·페이지
번호를 보존한다. 청킹 입력은 `data/raw/documents/`의 PDF이며 `plants.json`을 읽지 않는다.

직접 저장하는 RAG1 텍스트나 검색 질문도 512토큰을 넘으면 추론 전에 오류를 낸다.
RAG1 텍스트가 길면 `config/domain.json`의 검색용 필드를 조정하고, 질문은 길이를 줄인다.
긴 입력의 끝부분을 조용히 버리지 않는다.

## 설치

Git Bash에서 프로젝트 루트 기준으로 실행한다. BGE-M3용 런타임을 이미 설치했다면 같은
라이브러리를 재사용한다. 모델 가중치와 토크나이저는 E5용으로 따로 다운로드한다.

```bash
./.venv/Scripts/python.exe -m pip install torch --index-url https://download.pytorch.org/whl/cu128
./.venv/Scripts/python.exe -m pip install -r requirements-e5-base.txt
```

`requirements-e5-base.txt`는 동일한 패키지 버전을 유지하도록 BGE-M3 패키지 목록을 참조한다.
어느 모델을 다운로드할지는 실행하는 Python 모듈이 결정한다. GMS 키는 필요하지 않다.

## 실행

```bash
# PDF 청킹: 토크나이저만 사용하며 GPU 추론/DB 저장은 하지 않는다.
./.venv/Scripts/python.exe -X utf8 -m src.vectorstore.chunking_e5_base

# 실제 문서/질문 GPU 임베딩과 768차원·정규화 확인, 저장소 준비
./.venv/Scripts/python.exe -X utf8 -m src.vectorstore.store_e5_base

# RAG1 및 RAG2 색인
./.venv/Scripts/python.exe -X utf8 -m scripts.index_items --embedding-backend e5-base
./.venv/Scripts/python.exe -X utf8 -m scripts.index_documents --embedding-backend e5-base
```

첫 실행에는 인터넷이 필요하고 `storage/models/`에 모델 파일을 캐시한다.
GPU 메모리가 부족하면 `store_e5_base.py`의 `DEFAULT_BATCH_SIZE`를 줄인다.

`scripts.index_documents --embedding-backend e5-base --dry-run`은 토크나이저와 PDF 추출만
사용하며 DB를 열지 않는다. `scripts.index_items --dry-run`은 모델 없이 텍스트 생성을 확인하므로
E5의 실제 토큰 한도 검사는 색인할 때 수행된다.

## 결과와 검색

| 대상 | 위치/이름 |
| --- | --- |
| 별도 청크 출력 | `data/processed/documents/pdf_chunks_e5_base.json` |
| 기본 RAG1 컬렉션 | `item_metadata_e5_base` |
| 기본 RAG2 컬렉션 | `external_documents_e5_base` |
| DB 디렉터리 | `settings.json`의 `paths.vector_store` |

기본 컬렉션 이름에 `_e5_base`를 붙인다. API/BGE-M3의 벡터와 별도로 원문을 다시 임베딩한다.
색인 명령은 현재 PDF와 설정으로 청크를 다시 만들며 저장된 청크 JSON을 입력으로 쓰지 않는다.

검색에서도 E5 저장소를 열어야 질문에 `query: `가 적용된다. 직접 접두사를 붙일 필요는 없다.

```python
from src.config import load_settings
from src.vectorstore.store_e5_base import create_stores

item_store, document_store = create_stores(load_settings())
results = document_store.similarity_search("흙이 마르면 물을 주나요?", k=5)
```

규격과 접두사는 [공식 E5 모델 카드](https://huggingface.co/intfloat/multilingual-e5-base),
로컬 연결은 [LangChain 문서](https://docs.langchain.com/oss/python/integrations/embeddings/huggingfacehub),
CUDA 설치는 [PyTorch 안내](https://pytorch.org/get-started/locally/)를 참고했다.
