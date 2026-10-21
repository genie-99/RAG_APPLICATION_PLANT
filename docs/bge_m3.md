# BAAI/bge-m3 로컬 GPU 임베딩

`store_bge_m3.py`는 BGE-M3 모델을 NVIDIA GPU에 올리고 두 Chroma 컬렉션을 준비한다.
`chunking_bge_m3.py`는 실제 PDF를 읽어 분할한 뒤 BGE-M3 토크나이저로 입력 길이를 검사한다.
파일명에는 `/`를 넣을 수 없고 Python 모듈명에는 밑줄을 쓰므로 모델 접미사는 `_bge_m3`로 정했다.

## 설치

프로젝트 루트의 Git Bash에서 실행한다. RTX 5060 Ti용 CUDA 12.8 PyTorch를 먼저 설치한다.
그다음 로컬 색인에 필요한 패키지를 설치한다. GMS 키를 추가하거나 변경할 필요는 없다.

```bash
./.venv/Scripts/python.exe -m pip install torch --index-url https://download.pytorch.org/whl/cu128
./.venv/Scripts/python.exe -m pip install -r requirements-bge-m3.txt
./.venv/Scripts/python.exe -c "import torch; print(torch.__version__); print('CUDA:', torch.version.cuda); print('GPU 사용 가능:', torch.cuda.is_available())"
```

`GPU 사용 가능: True`를 확인한다. 모델을 처음 내려받을 때는 인터넷 연결과 수 GB의 디스크 여유가
필요하다. 모델과 토크나이저는 프로젝트의 `storage/models/`에 캐시된다.
GPU 메모리가 부족하면 `store_bge_m3.py`의 `DEFAULT_BATCH_SIZE`를 줄일 수 있다.

## 실행

```bash
# PDF 청킹과 토큰 길이 검증. GPU 추론은 하지 않는다.
./.venv/Scripts/python.exe -X utf8 -m src.vectorstore.chunking_bge_m3

# 모델 로딩, 실제 GPU 임베딩 1회, 1024차원/정규화 검사, 저장소 준비
./.venv/Scripts/python.exe -X utf8 -m src.vectorstore.store_bge_m3

# RAG1: 식물 기본 정보 → 로컬 임베딩 → 저장
./.venv/Scripts/python.exe -X utf8 -m scripts.index_items --embedding-backend bge-m3

# RAG2: PDF 전체 페이지 → 청킹/길이 검증 → 로컬 임베딩 → 저장
./.venv/Scripts/python.exe -X utf8 -m scripts.index_documents --embedding-backend bge-m3
```

각 명령은 별도 Python 프로세스이므로 임베딩 명령마다 모델을 GPU에 다시 로딩한다.
한 프로세스 안에서는 RAG1과 RAG2가 모델 객체 하나를 공유한다.

`scripts.index_documents --embedding-backend bge-m3 --dry-run`은 임베딩과 DB 저장 없이
PDF 입력을 확인한다. 토크나이저 다운로드와 PDF 추출 캐시 생성은 일어날 수 있다.
`scripts.index_items --dry-run`은 모델 없이 식물 검색 텍스트만 확인한다.

## 저장 위치와 검색 연결

| 대상 | 위치/이름 |
| --- | --- |
| PDF 원문 | `data/raw/documents/*.pdf` |
| 별도 청크 출력 | `data/processed/documents/pdf_chunks_bge_m3.json` |
| Chroma | `config/settings.json`의 `paths.vector_store` |
| RAG1 컬렉션 | 기본 설정에서 `item_metadata_bge_m3` |
| RAG2 컬렉션 | 기본 설정에서 `external_documents_bge_m3` |

기본 컬렉션 이름에 `_bge_m3`가 자동으로 붙는다. API로 만든 벡터와 BGE-M3 벡터는 섞지 않는다.
색인 명령은 현재 PDF/설정으로 청크를 만들기 때문에 저장된 청크 JSON을 수동 편집해도 색인 입력은
달라지지 않는다. 원문 PDF와 기존 `pdf_chunks.json`은 변경하지 않는다.

검색 코드에서도 BGE-M3 저장소 함수를 사용해야 질문을 같은 모델로 임베딩한다.

```python
from src.config import load_settings
from src.vectorstore.store_bge_m3 import create_stores

item_store, document_store = create_stores(load_settings())
results = document_store.similarity_search("물을 얼마나 자주 줘야 하나요?", k=5)
```

청킹의 `chunk_size=1000`, `chunk_overlap=200`은 계속 글자 수다. 토크나이저로 계산한 길이는
특수 토큰을 포함해 8192 이하인지 별도로 확인한다. 초과하면 저장 전에 중단하므로 `chunk_size`를
줄여 다시 실행한다. 청킹은 원문 내용, 식물/문서 ID, 원본 쪽 번호와 출처 URL을 유지한다.
이 길이 검사는 PDF 청크에 적용된다. 직접 넣는 긴 RAG1 텍스트나 질문도 모델 입력 한도를 고려해야 한다.

## 검증

```bash
./.venv/Scripts/python.exe -X utf8 -B -m unittest discover -s tests/unit -p "test_bge_m3.py" -v
```

자동 검사는 가짜 토크나이저/GPU/저장소로 출처 보존, 토큰 초과 거부, 컬렉션 구분과 색인 경로를
검증한다. 실제 모델 다운로드·CUDA 실행 확인은 위 `store_bge_m3` 명령으로 별도 수행한다.

모델 규격은 [BAAI 모델 카드](https://huggingface.co/BAAI/bge-m3), 로컬 연결 방식은
[LangChain 공식 문서](https://docs.langchain.com/oss/python/integrations/embeddings/huggingfacehub),
설치는 [PyTorch 안내](https://pytorch.org/get-started/locally/)를 참고했다.
