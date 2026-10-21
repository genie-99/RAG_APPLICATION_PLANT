# 프로젝트 사전 준비와 파일 실행 흐름

현재 프로젝트 코드를 기준으로, 처음 환경을 준비하고 검색용 데이터를 만드는 흐름을 정리했습니다.

- **초록색**: 현재 구현된 처리 또는 실행 가능한 확인용 진입점
- **파란색**: 설정, 입력 데이터, 공통 자료형
- **주황색**: 아직 구현하거나 연결해야 하는 처리
- **보라색**: 처리 결과 또는 저장 목적지. 저장 목적지는 아직 데이터가 들어갔다는 뜻이 아닙니다.

JSON과 CSV는 Python 코드가 읽는 데이터입니다. `src/models.py`는 `DomainItem`, `SourceDocument`, `Chunk` 같은 자료형을 정의하며, 별도의 작업 명령으로 실행하지 않습니다.

## 1. 처음 환경을 준비할 때 사용하는 파일

| 파일 또는 폴더 | 역할 | 사용하는 시점 |
| --- | --- | --- |
| `requirements.txt` | 필요한 Python 라이브러리와 버전 목록 | 가상환경에 라이브러리를 설치할 때 |
| `.venv/` | 이 프로젝트의 Python 실행 환경과 설치한 라이브러리 | Python 명령을 실행할 때 |
| `.env.example` | 환경변수 작성 예시 | 처음 `.env`를 준비할 때 참고 |
| `.env` | API 인증정보 등 실행 환경 설정 | `load_environment()`를 호출하는 코드에서 읽음 |
| `src/config.py` | 프로젝트 기준 경로 계산, JSON 설정과 환경변수 읽기 | 설정이 필요한 함수에서 호출 |
| `config/settings.json` | 데이터 경로, 컬렉션 이름, 청킹 크기와 겹침 등 | 데이터 준비와 검색 설정을 읽을 때 |
| `config/domain.json` | 식물 텍스트에 포함할 필드 등 도메인 설정 | RAG1 텍스트를 구성할 때 |
| `scripts/check_gms.py` | GMS API 연결을 별도로 확인하는 스크립트 | API 연결을 확인하고 싶을 때 선택 실행 |

가상환경 활성화는 현재 터미널이 프로젝트의 Python을 선택하게 합니다. 아래 명령은 프로젝트 최상위 폴더의 **Git Bash**에서 사용합니다.

```bash
source .venv/Scripts/activate
```

활성화하지 않고도 `./.venv/Scripts/python.exe`로 Python을 직접 지정할 수 있습니다. 아래 그림의 설치와 API 확인은 각각 따로 실행하는 작업이며, 프로젝트 폴더를 열었다고 자동으로 실행되지는 않습니다.

```mermaid
flowchart TD
    REQ["requirements.txt<br/>라이브러리 설치 목록"] -->|"설치 명령에서 읽음"| VENV[".venv/<br/>프로젝트 가상환경"]
    VENV --> PY[".venv/Scripts/python.exe<br/>프로젝트에서 사용할 Python"]

    PY -->|"직접 선택해 실행"| R1["src/data/text_builder.py<br/>RAG1 텍스트 변환 확인"]
    PY -->|"직접 선택해 실행"| R2["src/vectorstore/chunking.py<br/>RAG2 청킹 확인"]
    PY -->|"선택적으로 실행"| API["scripts/check_gms.py<br/>API 연결 확인"]
    API --> CFG["src/config.py<br/>load_environment 호출"]
    ENV[".env<br/>API 환경 설정"] -.->|"읽어들임"| CFG
    EXAMPLE[".env.example<br/>작성 예시"] -.->|"처음 작성할 때 참고"| ENV
    CFG -->|"환경 설정을 읽은 뒤 요청"| REMOTE["GMS API<br/>외부 서비스"]

    PY -->|"Streamlit 실행 명령"| APP["app.py"]
    APP --> UI["src/ui/layout.py<br/>render_app 호출"]
    UI --> SCREEN["현재: 준비 중 안내 화면"]

    classDef ready fill:#e8f5e9,stroke:#2e7d32,color:#111;
    classDef data fill:#e3f2fd,stroke:#1565c0,color:#111;
    classDef result fill:#f3e5f5,stroke:#7b1fa2,color:#111;
    class VENV,PY,R1,R2,API,CFG,APP,UI ready;
    class REQ,ENV,EXAMPLE data;
    class REMOTE,SCREEN result;
```

`check_gms.py`는 외부 API를 실제로 호출하는 별도 확인용 코드입니다. 이 문서를 작성하면서 API 요청은 실행하지 않았습니다. 현재 텍스트 변환과 청킹 확인 명령은 이 스크립트나 `.env`를 사용하지 않습니다.

## 2. 현재 실행되는 RAG1 준비 흐름

시작 파일은 `src/data/text_builder.py`입니다. 이 파일의 `__main__` 부분이 로더와 설정 함수를 호출한 뒤, 식물별 텍스트를 만듭니다.

```bash
./.venv/Scripts/python.exe -m src.data.text_builder
```

그림의 실선은 처리 순서이고, 점선은 해당 처리에 들어가는 데이터 또는 자료형 정의입니다.

```mermaid
flowchart TD
    START["명령 실행<br/>python -m src.data.text_builder"] --> MAIN["src/data/text_builder.py<br/>__main__에서 시작"]
    MAIN --> LOAD["1. src/data/loader.py<br/>load_items 호출<br/>JSON 검증 및 DomainItem 생성"]
    ITEMS["data/raw/items.json<br/>실제 식물 메타데이터 100건"] -.->|"입력 데이터"| LOAD
    MODELS["src/models.py<br/>DomainItem 및 SourceRef 정의"] -.->|"객체 형식"| LOAD

    LOAD -->|"항목 목록을 받은 뒤"| CONFIG["2. src/config.py<br/>load_domain 호출"]
    SETTINGS["config/settings.json<br/>domain_file 경로"] -.->|"먼저 읽음"| CONFIG
    DOMAIN["config/domain.json<br/>item_text_fields 설정"] -.->|"이어서 읽음"| CONFIG

    CONFIG --> BUILD["3. src/data/text_builder.py<br/>build_item_text를 식물마다 호출"]
    BUILD --> TEXTS["메모리<br/>식물별 검색용 텍스트 100개"]
    TEXTS --> PRINT["터미널 출력<br/>변환한 개수와 첫 번째 텍스트"]

    classDef ready fill:#e8f5e9,stroke:#2e7d32,color:#111;
    classDef data fill:#e3f2fd,stroke:#1565c0,color:#111;
    classDef result fill:#f3e5f5,stroke:#7b1fa2,color:#111;
    class START,MAIN,LOAD,CONFIG,BUILD ready;
    class ITEMS,MODELS,SETTINGS,DOMAIN data;
    class TEXTS,PRINT result;
```

- `loader.py`는 JSON을 읽고 검증해서 `DomainItem` 객체 목록을 반환합니다.
- `text_builder.py`는 그 객체를 받아 `식물명: ...`, `물주기: ...` 같은 검색용 문자열을 만듭니다.
- RAG1은 식물 한 개를 검색 단위 하나로 취급하므로 `chunking.py`를 거치지 않습니다.
- 현재 명령은 텍스트를 메모리에 만들고 결과를 출력합니다. 임베딩 생성이나 파일·DB 저장은 하지 않습니다.

`loader.py`를 먼저 별도로 실행할 필요는 없습니다. `text_builder.py`가 `load_items()`를 호출합니다. 참고로 `python -m src.data.loader`를 별도로 실행하면, 현재 코드는 `items.json` 대신 `items.example.json` 예시 1건을 확인합니다.

## 3. 현재 실행되는 RAG2 청킹 확인 흐름

시작 파일은 `src/vectorstore/chunking.py`입니다. 현재 코드는 `data/raw/documents/`의 PDF를 읽고, 청킹 결과를 `data/processed/documents/pdf_chunks.json`에 저장합니다.

```bash
./.venv/Scripts/python.exe -m src.vectorstore.chunking
```

```mermaid
flowchart TD
    START["명령 실행<br/>python -m src.vectorstore.chunking"] --> MAIN["src/vectorstore/chunking.py<br/>__main__에서 시작"]
    MAIN --> CONFIG["1. src/config.py<br/>load_settings 호출"]
    SETTINGS["config/settings.json<br/>입력 경로 및 청킹 설정"] -.->|"설정 읽기"| CONFIG

    CONFIG --> DOC_LOAD["2. src/collectors/local_files.py<br/>load_pdf_directory 및 load_pdf 호출"]
    PDF["data/raw/documents/<br/>PDF 및 다운로드 기록"] -.->|"원문 및 식물 ID"| DOC_LOAD
    DOC_LOAD --> EXTRACT["3. src/collectors/pdf_text.py<br/>텍스트 추출 및 필요한 페이지 OCR<br/>동일 파일은 추출 캐시 재사용"]
    SOURCE_MODEL["src/models.py<br/>SourceDocument 및 SourceRef 정의"] -.->|"문서 객체 형식"| DOC_LOAD

    EXTRACT -->|"페이지별 SourceDocument"| SPLIT["4. src/vectorstore/chunking.py<br/>split_document 호출<br/>최대 1000자, 겹침 200자"]
    CHUNK_MODEL["src/models.py<br/>Chunk 정의"] -.->|"청크 객체 형식"| SPLIT
    SPLIT --> CHUNKS["메모리<br/>Chunk 객체 목록"]
    CHUNKS --> SAVE["data/processed/documents/pdf_chunks.json<br/>청킹 결과 저장"]
    CHUNKS --> PRINT["터미널 출력<br/>문서 수, 청크 수, 첫 청크와 출처"]

    classDef ready fill:#e8f5e9,stroke:#2e7d32,color:#111;
    classDef data fill:#e3f2fd,stroke:#1565c0,color:#111;
    classDef result fill:#f3e5f5,stroke:#7b1fa2,color:#111;
    class START,MAIN,CONFIG,DOC_LOAD,EXTRACT,SPLIT ready;
    class SETTINGS,PDF,SOURCE_MODEL,CHUNK_MODEL data;
    class CHUNKS,SAVE,PRINT result;
```

청킹 자체는 글자 수에 따라 자르는 코드이며 AI 모델을 사용하지 않습니다. 이 명령은 청크를 JSON 파일로 저장하고 개수와 첫 청크를 출력합니다. 임베딩과 Chroma 저장은 실행하지 않습니다.

현재 저장된 `pdf_chunks.json`에는 PDF 100건의 본문 페이지 200개에 해당하는 청크 203개가 있습니다. 문서 길이와 청킹 설정을 바꾸면 이 수는 달라집니다.

`plants.json`은 이전 요약 문서 묶음이며 현재 PDF 청킹 명령의 입력이 아닙니다. `pdf_chunks.json`은 청킹 결과를 확인하고 재사용하기 위한 파일입니다. 색인 함수에는 `Chunk` 객체 목록을 바로 넘길 수도 있으므로 중간 JSON이 필수는 아닙니다.

## 4. 임베딩과 DB 저장 실행 흐름

`scripts/index_items.py`와 `scripts/index_documents.py`가 각각 RAG1과 RAG2의 전체 준비 과정을 실행합니다. 아래 단계는 코드로 연결되어 있으며, 실제 임베딩·DB 저장에는 저장소 라이브러리 설치와 API 설정이 필요합니다.

```mermaid
flowchart TD
    subgraph RAG1["RAG1: 식물 메타데이터 준비"]
        S1["scripts/index_items.py<br/>RAG1 전체 준비 실행<br/>--dry-run으로 입력 확인 가능"]
        I1["data/raw/items.json"]
        L1["src/data/loader.py<br/>load_items"]
        T1["src/data/text_builder.py<br/>build_item_text"]
        W1["src/vectorstore/indexing.py<br/>index_items<br/>구현 완료"]
        E1["저장소의 add_texts 호출<br/>식물별 텍스트를 임베딩 및 저장<br/>실제 API 연동 미검증"]
        C1["Chroma 컬렉션<br/>item_metadata"]
        S1 --> L1
        I1 -.->|"입력"| L1
        L1 --> W1 --> T1 --> E1 --> C1
    end

    subgraph RAG2["RAG2: 원문 문서 준비"]
        S2["scripts/index_documents.py<br/>RAG2 전체 준비 실행<br/>--dry-run으로 입력 확인 가능"]
        I2["data/raw/documents/<br/>원문 파일을 저장할 위치"]
        L2["src/collectors/local_files.py<br/>PDF 읽기 및 SourceDocument 생성"]
        T2["src/vectorstore/chunking.py<br/>split_document"]
        W2["src/vectorstore/indexing.py<br/>index_document_chunks<br/>구현 완료"]
        E2["저장소의 add_texts 호출<br/>문서 청크를 임베딩 및 저장<br/>실제 API 연동 미검증"]
        C2["Chroma 컬렉션<br/>external_documents"]
        S2 --> L2
        I2 -.->|"입력"| L2
        L2 --> T2 --> W2 --> E2 --> C2
    end

    STORE["src/vectorstore/store.py<br/>create_stores<br/>임베딩 클라이언트 및 두 컬렉션 준비<br/>구현 완료 - 패키지 설치 후 실행"]
    S1 -.->|"저장소 초기화"| STORE
    S2 -.->|"저장소 초기화"| STORE
    STORE -.->|"저장소 제공"| W1
    STORE -.->|"저장소 제공"| W2
    CONFIG["src/config.py<br/>config/settings.json 및 환경 설정"] -.->|"초기화에 필요한 설정"| STORE
    C1 --> DISK["storage/chroma/<br/>DB가 영속 저장될 위치"]
    C2 --> DISK

    classDef ready fill:#e8f5e9,stroke:#2e7d32,color:#111;
    classDef data fill:#e3f2fd,stroke:#1565c0,color:#111;
    classDef pending fill:#fff3e0,stroke:#ef6c00,color:#111;
    classDef result fill:#f3e5f5,stroke:#7b1fa2,color:#111;
    class S1,S2,L1,L2,T1,T2,W1,W2,E1,E2,STORE ready;
    class I1,I2,CONFIG data;
    class C1,C2,DISK result;
```

이 그림은 처리 단계와 데이터의 이동을 나타냅니다. `store.py`는 임베딩 클라이언트 하나와 두 Chroma 컬렉션을 준비합니다. `indexing.py`는 반환받은 저장소의 `add_texts()`를 통해 임베딩과 저장을 요청합니다. RAG1은 `index_items()` 내부에서 `build_item_text()`를 호출하고, RAG2는 미리 만든 `Chunk` 목록을 `index_document_chunks()`에 전달합니다.

색인 함수는 같은 ID를 갱신하므로 재실행해도 건수가 누적되지 않습니다. RAG2는 새 청크의 저장을 확인한 뒤 같은 식물/문서의 오래된 청크를 정리합니다. **PDF 한 문서의 모든 페이지 청크를 모아 한 번에 전달해야 합니다.** `scripts/index_documents.py`가 전체 청크를 모아서 이 조건을 지킵니다. `src/vectorstore/indexing.py` 자체는 다른 코드에서 호출하는 함수 모음입니다.

먼저 입력 준비만 확인할 수 있습니다. RAG1은 항목 읽기와 텍스트 생성, RAG2는 PDF 읽기와 청킹까지 실행합니다. 이 옵션은 `.env`나 Chroma를 읽지 않고 임베딩 API를 호출하지 않습니다. PDF 추출 캐시는 생성·갱신될 수 있습니다.

```bash
./.venv/Scripts/python.exe -X utf8 -m scripts.index_items --dry-run
./.venv/Scripts/python.exe -X utf8 -m scripts.index_documents --dry-run
```

저장소 라이브러리와 API 설정을 준비한 뒤 `--dry-run`을 빼면 실제로 저장합니다.

```bash
./.venv/Scripts/python.exe -X utf8 -m scripts.index_items
./.venv/Scripts/python.exe -X utf8 -m scripts.index_documents
```

실행 결과에는 이번 입력의 저장 확인 건수와 색인 전후 컬렉션 전체 건수가 표시됩니다. 같은 데이터로 다시 실행하면 전체 건수는 유지되지만 임베딩 API는 다시 요청합니다. 입력에서 사라진 식물이나 PDF 전체를 자동 삭제하는 기능은 없습니다. 실패하면 완료 메시지를 출력하지 않고 0이 아닌 종료 코드로 끝납니다.

`python -m src.vectorstore.store`로 저장소 준비를 실행합니다. `.env`의 `gms_key`와 선택적인 `OPENAI_BASE_URL`, `EMBEDDING_MODEL`을 읽습니다. 모델이 비어 있으면 `text-embedding-3-small`을 사용하며, 모델별 특징과 로컬 모델의 연결 조건은 `store.py`의 주석에 있습니다. 이 명령은 초기화만 하므로 API 키 유효성이나 GMS의 모델 접근 권한을 확인하지 않습니다.

| 파일 | 연결할 책임 | 현재 상태 |
| --- | --- | --- |
| `scripts/index_items.py` | 항목 읽기, 텍스트 구성, RAG1 색인 전체 실행 | 구현 완료. 실제 입력의 `--dry-run` 확인 |
| `scripts/index_documents.py` | 저장된 원문 읽기, 청킹, RAG2 색인 전체 실행 | 구현 완료. 실제 PDF의 `--dry-run` 확인 |
| `src/vectorstore/store.py` | 임베딩 모델과 Chroma 컬렉션 초기화, 기존 모델 설정 확인 | 구현 완료. 실제 DB 연동은 패키지 설치 후 검증 필요 |
| `src/vectorstore/indexing.py` | 본문·벡터·출처 저장과 기존 데이터 갱신, 실제 저장 결과 확인 | 구현 완료. 실제 DB/API 연동은 패키지 설치 후 검증 필요 |

## 5. 함께 있는 파일 중 알아둘 것

| 파일 또는 폴더 | 역할과 현재 실행 관계 |
| --- | --- |
| `data/raw/items.example.json` | 입력 형식 예시. `loader.py`의 단독 확인 명령에서만 사용하며, 위 RAG1 실행은 실제 데이터인 `items.json`을 사용 |
| `data/sources.csv` | 출처 기록 파일. 위 텍스트 변환·청킹 확인 명령에서는 읽지 않음 |
| `scripts/collect_documents.py` | 외부 문서를 자동 수집하는 흐름의 진입점. 현재 미구현 |
| `src/services/ingestion.py` | 검색어 추출, 문서 후보 선별, 수집·색인을 조율할 위치. 현재 미구현 |
| `storage/cache/` | PDF 추출/OCR 캐시는 구현되어 재사용 중. 검색어 기반 수집·색인 완료 캐시는 미구현 |
| `app.py` → `src/ui/layout.py` | 현재는 준비 중 안내 화면만 표시하며, 앞의 데이터 준비 명령들을 자동으로 실행하지 않음 |

두 실행 스크립트의 `--dry-run`으로 식물 텍스트 100개와 PDF 100건·본문 페이지 200개·청크 203개를 확인했습니다. 실행 스크립트의 저장 연결과 중복 방지는 메모리 테스트 저장소로 검증했습니다. 실제 임베딩 API는 호출하지 않았고, `storage/chroma/`에는 아직 `.gitkeep`만 있습니다.

실행 스크립트 테스트는 `tests/unit/test_index_scripts.py`에 있습니다. 저장소·색인·PDF 처리 테스트와 함께 `python -m unittest discover -s tests/unit -v`로 확인합니다. Chroma/LangChain 패키지가 없으면 실제 DB 연동 테스트 2개는 건너뜁니다. 테스트는 외부 API 대신 테스트용 임베딩을 사용합니다.
