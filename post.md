# 사전 색인 이후의 실행 아키텍처와 파일·메서드 호출 흐름

이 문서는 [pre.md](pre.md)의 데이터 준비·청킹·색인 이후, **사용자가 화면을 열고 식물을 선택한 다음 질문했을 때 어떤 파일의 어떤 함수가 호출되어야 하는지** 설명합니다. 설명의 기준은 아래 작성 시점의 Python 코드, 프롬프트, 설정입니다.

> **작성 기준: 2026-10-21, 커밋 `353af13`.** 문서의 “현재”, “구현”, “미구현”과 파일 존재 여부는 당시 별도 worktree에서 확인한 상태를 뜻합니다. 이후 원본 프로젝트에서 진행한 구현 변경은 이 문서의 상태 설명에 포함하지 않았습니다.

핵심 요청 경로는 다음과 같습니다.

```text
app.py
  → src/ui/layout.py::render_app()
  → src/services/chat.py::answer_question(item_id, question, history)
  → 필요한 문서의 색인 준비
  → src/rag/graph.py::build_graph()가 만든 그래프의 invoke(state)
  → src/rag/nodes.py::retrieve(state)
  → src/rag/nodes.py::generate(state)
  → ChatResponse
  → src/ui/components.py::render_response(response)
```

**위 경로는 연결할 실행 설계입니다. 현재 앱이 실제로 실행하는 부분은 `render_app()`의 준비 안내 화면까지입니다.** 사전 처리 함수의 구현과 사용자 요청을 끝까지 처리하는 기능의 구현은 각각 확인해야 합니다.

## 1. 지금 실행되는 범위와 이 문서의 표기

### 1.1 현재 실제 실행 경로

프로젝트 루트에서 필요한 패키지가 설치된 Python으로 다음 명령을 실행합니다.

```powershell
python -m streamlit run app.py
```

현재 [app.py](app.py)는 `src.ui.layout.render_app`을 가져온 뒤 `if __name__ == "__main__"`에서 호출합니다. 별도의 `app.main()` 함수는 없습니다.

```mermaid
flowchart TD
    launch["python -m streamlit run app.py"] --> entry["app.py: __main__"]
    entry --> renderApp["src/ui/layout.py: render_app()"]
    renderApp --> pageConfig["st.set_page_config()"]
    pageConfig --> pageTitle["st.title()"]
    pageTitle --> info["st.info(): 서비스를 준비 중입니다"]
    info --> description["st.write(): 기능 연결 안내"]

    classDef ready fill:#e8f5e9,stroke:#2e7d32,color:#111;
    class launch,entry,renderApp,pageConfig,pageTitle,info,description ready;
```

이 경로에는 `load_items()`, `create_stores()`, `answer_question()`, `build_graph()` 호출이 없습니다. 따라서 현재 앱을 켜는 것만으로 PDF를 읽거나 색인하거나 LLM에 질문하지 않습니다.

### 1.2 구현 상태를 읽는 방법

| 표기 | 의미 | 대표 코드 |
| --- | --- | --- |
| 구현 | 함수 본문이 구현되어 있음. 실행에는 해당 입력·패키지·환경이 필요 | `load_items()`, 세 종류의 `create_stores()`, `index_document_chunks()`, `render_prompt()` |
| 골격 | 일부 책임만 구현되어 있음 | 안내만 표시하는 `render_app()`, 노드와 간선만 연결하는 `build_graph()` |
| 미구현 | 함수는 있지만 호출하면 `NotImplementedError` 발생 | `answer_question()`, `retrieve()`, `generate()`, `render_response()` |
| 연결 설계 / 제안 | 기존 함수들을 연결하거나 추가로 결정해야 할 동작 | 앱 자원 재사용, 저장소·LLM 주입, 요청 오류 처리, 색인 상태 조회 |

이후 다이어그램은 별도 표시가 없는 한 **연결 설계**입니다. 초록색 노드는 재사용할 구현이 있다는 의미이며, 그 노드까지 앱에서 연결되었다는 의미는 아닙니다. 주황색은 미구현 처리, 파란색은 입력·설정, 보라색은 저장소·결과입니다.

작성 시 확인한 이 작업 사본에는 `data/raw/items.example.json`이 있고, `data/raw/items.json`과 `.venv/`는 없으며, `storage/chroma/`에는 `.gitkeep`만 있습니다. 다른 작업 폴더의 데이터·DB 상태는 이 확인에 포함하지 않았습니다. 이 문서의 사용자 질의 흐름은 실행 환경에서 실제 항목과 선택한 모델의 색인이 준비되었다는 전제를 둡니다.

## 2. 실행 중 각 계층이 맡는 일

```mermaid
flowchart TB
    user["사용자: 항목 선택과 질문"] --> ui

    subgraph uiLayer["화면 계층: src/ui"]
        ui["layout.py: render_app()"]
        session["session.py: get_history()"]
        responseView["components.py: render_response()"]
        ui --> session
    end

    subgraph serviceLayer["요청 조율 계층: src/services"]
        chat["chat.py: answer_question()"]
        ingestion["ingestion.py: ensure_documents_indexed()"]
        discovery["discovery.py: discover_items()"]
        feature["domain_feature.py: run_domain_feature()"]
        chat --> ingestion
    end

    subgraph ragLayer["검색과 생성 계층: src/rag"]
        compiledGraph["graph.py: build_graph()와 그래프 실행"]
        retrieveNode["nodes.py: retrieve()"]
        retrieval["retrieval.py: retrieve_evidence()"]
        generateNode["nodes.py: generate()"]
        prompt["prompts.py: render_prompt()"]
        citations["citations.py: select_cited_evidence()"]
        compiledGraph --> retrieveNode --> generateNode
        retrieveNode --> retrieval
        generateNode --> prompt
        generateNode --> citations
    end

    subgraph dataLayer["자료와 저장소"]
        collectors["src/collectors: 원문 확보"]
        indexing["src/vectorstore: split_document()와 index_document_chunks()"]
        itemStore[("RAG1: 항목 메타데이터")]
        documentStore[("RAG2: 문서 청크")]
    end

    ui --> chat
    ui --> discovery
    ui --> feature
    chat --> compiledGraph
    ingestion --> collectors --> indexing --> documentStore
    retrieval --> itemStore
    retrieval --> documentStore
    discovery --> itemStore
    feature -->|"공통 근거 처리 재사용"| retrieval
    generateNode --> llm["답변 생성 LLM: 연결 필요"]
    chat -->|"ChatResponse 반환"| responseView
    responseView --> result["답변과 실제 인용한 출처 표시"]

    classDef ready fill:#e8f5e9,stroke:#2e7d32,color:#111;
    classDef pending fill:#fff3e0,stroke:#ef6c00,color:#111;
    classDef data fill:#e3f2fd,stroke:#1565c0,color:#111;
    classDef output fill:#f3e5f5,stroke:#7b1fa2,color:#111;
    class indexing,prompt ready;
    class session,responseView,chat,ingestion,discovery,feature,retrieveNode,retrieval,generateNode,citations,llm pending;
    class user data;
    class itemStore,documentStore,result output;
```

이 그림은 계층별 의존 관계를 보여 줍니다. 자세한 호출 순서는 뒤의 시퀀스 다이어그램을 따릅니다. `collectors`에는 구현된 로컬 PDF 로더와 미구현 웹 수집기가 함께 있습니다.

| 계층 | 실행 중 책임 | 다음 계층에 넘기는 것 |
| --- | --- | --- |
| UI | 선택 항목, 질문, 항목별 기록을 받고 진행 상태와 결과 표시 | `item_id`, `question`, `history` |
| 서비스 | 입력·준비 상태 확인, 필요한 수집 조율, 그래프 호출, 응답 포장 | 초기 `RAGState`, 마지막에는 `ChatResponse` |
| RAG | 질문에 맞는 근거 확보, 답변 생성, 인용 번호 검증 | `Evidence` 목록과 검증한 답변 결과 |
| 수집·색인 | 부족한 원문 확보, 청킹, 임베딩, 저장 | `SourceDocument`, `Chunk`, 저장 확인 건수 |
| 저장소 | 이미 저장한 본문·벡터·출처 조회 | 항목 레코드와 문서 검색 결과 |

UI에서 검색·생성 규칙을 직접 구현하지 않고 서비스 호출로 모으면, 선택적인 API 화면도 같은 서비스 코드를 사용할 수 있습니다. `src/models.py`와 `src/config.py`는 여러 계층이 참조하는 공통 계약과 설정입니다.

## 3. 화면을 처음 열 때 준비할 것

### 3.1 초기화 호출 순서

다음은 현재 함수들을 사용해 구성할 **초기화 설계**입니다. 화면에서 자원을 얻는 함수와 서비스 의존성 주입 코드는 아직 없습니다.

```mermaid
sequenceDiagram
    participant Entry as app.py
    participant UI as ui/layout.py
    participant Config as src/config.py
    participant Loader as data/loader.py
    participant Store as 선택한 store 모듈
    participant Graph as rag/graph.py

    Entry->>UI: render_app()
    UI->>Config: load_settings()
    Config-->>UI: 경로, 컬렉션, 검색 설정
    UI->>Config: load_domain()
    Config-->>UI: 최소 항목 수, 역할, 특화 기능 설정
    UI->>Loader: load_items(path, minimum_items)
    Loader-->>UI: list[DomainItem]
    UI->>Store: create_stores(settings)
    Store-->>UI: item_store, document_store
    UI->>UI: 생성용 LLM과 서비스 의존성 준비 - 추가 구현
    UI->>Graph: build_graph()
    Graph-->>UI: 컴파일된 그래프
    UI->>UI: 세션 초기화와 항목 선택 화면 표시 - 추가 구현
```

| 순서 | 파일·함수 | 입력과 반환값 | 실행 시 확인할 점 |
| --- | --- | --- | --- |
| 1 | [src/config.py](src/config.py) `load_settings()` | `config/settings.json` → `dict` | 데이터 경로, DB 경로, 컬렉션, 검색 설정 |
| 2 | 같은 파일 `load_domain()` | 도메인 JSON → `dict` | 내부에서 `load_settings()`로 도메인 파일 경로를 찾음 |
| 3 | 같은 파일 `project_path(relative_path)` | 상대 경로 → 프로젝트 기준 `Path` | 현재 터미널 위치에 의존하지 않는 파일 경로 |
| 4 | [src/data/loader.py](src/data/loader.py) `load_items(path, minimum_items)` | 항목 JSON → `list[DomainItem]` | 필수 필드, 중복 ID, 최소 건수 검증. 현재 설정의 최소 건수는 100 |
| 5 | 선택한 저장소 모듈 `create_stores(settings)` | 설정 → `(item_store, document_store)` | 사전 색인에 쓴 모델과 같은 컬렉션을 열어야 함 |
| 6 | 생성용 LLM 준비 | 생성 모델과 인증 설정 → 호출 가능한 클라이언트 | 서비스용 생성 클라이언트는 아직 없음 |
| 7 | [src/rag/graph.py](src/rag/graph.py) `build_graph()` | 인자 없음 → 컴파일된 그래프 | 그래프 구성과 실제 질문 실행은 별도 동작 |
| 8 | [src/ui/session.py](src/ui/session.py) 연결 | 사용자 세션 → 선택 항목과 항목별 기록 | 세션 초기화·기록 저장은 추가 구현 필요 |

초기화 중 데이터·모델·색인 준비를 확인하고, 준비가 되면 질문을 받도록 연결합니다. `create_stores()`는 없는 컬렉션을 새로 만들 수 있으므로 **저장소 객체가 반환되었다는 사실만으로 데이터 색인 완료를 판단할 수 없습니다.**

### 3.2 어떤 저장소의 `create_stores()`를 호출할 것인가

프로젝트에는 같은 이름의 저장소 생성 함수가 세 파일에 있습니다. 아래 선택지는 **코드에 존재하는 백엔드**이며, 앱의 선택 설정이나 선택 UI는 아직 연결되지 않았습니다.

```mermaid
flowchart TD
    choice{"사전 색인에 사용한 백엔드"}
    choice -->|"api"| api["store.py: create_stores()"]
    choice -->|"bge-m3"| bge["store_bge_m3.py: create_stores()"]
    choice -->|"e5-base"| eFive["store_e5_base.py: create_stores()"]

    api --> apiEmbedding["OpenAIEmbeddings 생성"]
    bge --> bgeEmbedding["create_embeddings(): 로컬 BGE-M3"]
    eFive --> eFiveEmbedding["create_embeddings(): 로컬 E5"]

    apiEmbedding --> apiCollections["item_metadata / external_documents"]
    bgeEmbedding --> bgeCollections["item_metadata_bge_m3 / external_documents_bge_m3"]
    eFiveEmbedding --> eFiveCollections["item_metadata_e5_base / external_documents_e5_base"]
    apiCollections --> pair["선택한 백엔드의 item_store, document_store 반환"]
    bgeCollections --> pair
    eFiveCollections --> pair
    pair --> reuse["요청 처리 시 같은 저장소와 임베딩 객체 재사용"]
```

| 백엔드 | 파일·함수 | 모델과 컬렉션 | 요청 시 동작 |
| --- | --- | --- | --- |
| API | [store.py](src/vectorstore/store.py) `create_stores()` | `EMBEDDING_MODEL`, 기본값 `text-embedding-3-small`. 설정의 기본 컬렉션 이름 사용 | 질문의 유사도 검색 시 임베딩 API 사용 |
| BGE-M3 | [store_bge_m3.py](src/vectorstore/store_bge_m3.py) `create_stores()` → `create_embeddings()` | 코드에서 `BAAI/bge-m3`, 1024차원, `_bge_m3` 접미사 사용 | 로컬 NVIDIA GPU로 질의 임베딩 |
| E5-base | [store_e5_base.py](src/vectorstore/store_e5_base.py) `create_stores()` → `create_embeddings()` | 코드에서 `intfloat/multilingual-e5-base`, 768차원, `_e5_base` 접미사 사용 | 로컬 NVIDIA GPU로 질의 임베딩. 질문에는 `query: `, 문서에는 `passage: ` 적용 |

각 `create_stores()`는 두 컬렉션이 하나의 임베딩 객체를 공유하도록 만들고, 컬렉션에 기록된 모델 정보를 `_check_embedding_identity()`로 확인합니다. 다른 모델로 저장한 벡터를 그대로 섞어 검색하면 안 됩니다.

API 버전은 `_store_settings()` → `load_environment()` → `_embedding_settings()` 순서로 경로·모델·주소·키를 준비합니다. 생성 자체는 임베딩 API를 호출하지 않으며, 키 유효성도 검증하지 않습니다. 로컬 버전은 모델 준비 시 가중치 다운로드가 필요할 수 있고, 현재 구현은 CUDA 사용 가능 여부를 확인합니다.

`scripts/index_items.py`와 `scripts/index_documents.py`에는 `--embedding-backend` 분기가 있습니다. 반면 `config/settings.json`에는 앱의 백엔드를 선택하는 키가 없고 `render_app()`도 이를 선택하지 않습니다. 색인에 썼던 선택을 앱 초기화에도 전달할 방법을 추가해야 합니다.

E5의 `create_embeddings()` 내부 `LengthCheckedE5Embeddings.embed_query()`는 접두사와 특수 토큰을 포함해 512토큰을 넘는 질문을 거부합니다. `embed_documents()`도 같은 한도를 검사합니다. 사용자 질문이 길 때의 안내는 서비스에서 연결해야 합니다.

### 3.3 자원과 사용자 기록의 수명

| 대상 | 재사용 범위에 대한 설계 | 이유 |
| --- | --- | --- |
| 임베딩 모델·저장소 | 같은 백엔드와 DB 설정에서 자원으로 재사용 | 질문마다 모델을 GPU에 다시 올리는 일을 피함 |
| 컴파일된 그래프·생성 클라이언트 | 동일한 의존성 설정에서 재사용 | 구성 비용을 줄임. 사용자 대화는 객체 안에 공유 저장하지 않음 |
| 항목 목록 | 입력 파일 변경을 반영할 수 있는 방식으로 재사용 | 선택할 때마다 전체 파일을 다시 파싱하지 않도록 구성 |
| `selected_item_id`, `histories` | 사용자 세션 안에서 관리 | 사용자와 항목 사이에 대화가 섞이지 않게 함 |
| `RAGState`, `Evidence`, `ChatResponse` | 질문 요청마다 새로 구성 | 이전 질문의 근거·안내가 다음 답변에 남지 않게 함 |

현재 자원 캐시 데코레이터나 저장소 관리 객체는 없습니다. 화면이 다시 그려질 때의 자원 재사용과, 새 질문을 제출했을 때만 서비스를 호출하는 구분은 UI 연결 과정에서 구현할 사항입니다.

## 4. 사용자가 질문 한 번을 제출했을 때

예를 들어 사용자가 선택한 식물에 대해 “물은 언제 주면 되나요?”라고 질문했다고 가정합니다. 항목 ID는 화면의 선택 값에서 가져오며, 질문 문장에서 식물 ID를 추측하지 않습니다.

### 4.1 요청 전체 시퀀스

```mermaid
sequenceDiagram
    actor User as 사용자
    participant UI as ui/layout.py
    participant Session as ui/session.py
    participant Chat as services/chat.py
    participant Ingestion as services/ingestion.py
    participant Graph as 컴파일된 RAG 그래프
    participant View as ui/components.py

    User->>UI: 선택 항목에 질문 제출
    UI->>Session: get_history(session, item_id)
    Session-->>UI: 이 항목의 이전 대화
    UI->>Chat: answer_question(item_id, question, history)
    Chat->>Chat: 항목과 설정, 저장소 준비 상태 확인
    Chat->>Ingestion: ensure_documents_indexed(item, question)
    alt 필요한 색인이 준비됨
        Ingestion-->>Chat: 추가 수집 없이 준비 완료
    else 새 원문 또는 재색인이 필요함
        Ingestion->>Ingestion: 수집과 색인 수행
        Ingestion-->>Chat: 성공 후 준비 완료
    end
    Chat->>Graph: invoke(초기 RAGState)
    Graph->>Graph: retrieve(state)
    Graph->>Graph: generate(state)
    Graph-->>Chat: answer, cited_evidence, notices가 담긴 상태
    Chat-->>UI: ChatResponse
    UI->>UI: 해당 항목의 질문과 답변을 세션에 저장
    UI->>View: render_response(response)
    View-->>User: 답변, 인용한 출처, 안내
```

이 시퀀스는 정상 완료 경로입니다. `ensure_documents_indexed()`의 “이미 준비됨” 판단을 포함해 서비스 본문은 미구현입니다. 오류 처리 경계는 12절에서 별도로 설명합니다.

### 4.2 함수별 데이터 전달

| 단계 | 호출되는 파일·함수 | 받는 값 | 반환하거나 갱신할 값 |
| --- | --- | --- | --- |
| 이전 기록 조회 | `src/ui/session.py::get_history(session, item_id)` | 사용자 세션, 선택 항목 ID | `list[dict[str, str]]` |
| 요청 조율 | `src/services/chat.py::answer_question(item_id, question, history)` | 선택 항목, 현재 질문, 이전 기록 | `ChatResponse` |
| 문서 준비 | `src/services/ingestion.py::ensure_documents_indexed(item, question)` | `DomainItem`, 질문 | 현재 시그니처의 반환형은 `None`. 필요한 저장 작업을 끝내는 역할 |
| 요청 상태 생성 | `answer_question()`에서 연결할 코드 | 항목 ID, 질문, 기록 | 초기 `RAGState` |
| 그래프 실행 | `build_graph()`가 반환한 객체의 `invoke(state)` | 초기 상태 | 두 노드가 갱신한 최종 상태 |
| 근거 검색 | `src/rag/nodes.py::retrieve(state)` | 현재 상태 | `{"evidence": ...}` 형태의 부분 갱신 설계 |
| 답변 생성 | `src/rag/nodes.py::generate(state)` | 질문·기록·근거 | `answer`, `cited_evidence`, `notices` 갱신 설계 |
| 화면 표시 | `src/ui/components.py::render_response(response)` | `ChatResponse` | 화면에 답변과 출처를 표시하며 반환형은 `None` |

UI에서는 현재 질문을 `question`에 한 번 전달하고, `history`에는 그 이전 기록을 전달하는 방식으로 연결할 수 있습니다. 응답이 돌아온 뒤 현재 질문과 답변을 함께 기록하면 생성 프롬프트에 같은 질문이 중복되는 일을 피할 수 있습니다. 이 저장 순서는 아직 구현되지 않은 UI 연결 제안입니다.

## 5. 문서 준비: 이미 만든 DB를 언제 쓰고, 언제 수집하는가

### 5.1 사전 색인이 준비된 요청

준비된 문서로 답할 수 있는 요청은 기존 DB를 조회합니다. 매 질문마다 `scripts/index_items.py`나 `scripts/index_documents.py`를 실행하는 구조로 연결하지 않습니다.

`ensure_documents_indexed()`의 책임은 필요한 문서가 검색 가능한 상태인지 확인하는 것입니다. 미리 색인한 PDF를 인정하고 반환하는 조건, 새 검색어의 원문을 수집하는 조건은 이 함수에 구현해야 합니다. **PDF 색인 스크립트는 현재 `collectors/cache.py::mark_indexed()`를 호출하지 않으므로, 사전 PDF 색인과 질문별 수집 완료 캐시는 자동으로 연결되어 있지 않습니다.**

### 5.2 추가 수집이 필요한 요청의 연결 설계

아래의 “색인 상태·지문 조회”와 “사전 문서 충분성 판단”은 추가 구현이 필요한 처리입니다. 현재 코드에 존재하지 않는 메서드 이름을 부여하지 않았습니다.

```mermaid
flowchart TD
    ensure["ingestion.py: ensure_documents_indexed(item, question)"]
    ensure --> prepared{"사전 문서가 준비되었다고 판단 가능한가?"}
    prepared -->|"예"| ready["검색 단계로 반환"]
    prepared -->|"추가 확인 필요"| keywords["extract_keywords(item, question)"]
    keywords --> exactName["항목의 정확한 이름 포함과 검색어 JSON 검증"]
    exactName --> cache["cache.py: get_cached_documents()"]
    cache --> hasCache{"재사용할 원문 캐시가 있는가?"}

    hasCache -->|"예"| fingerprint{"색인 상태와 현재 지문이 일치하는가?"}
    fingerprint -->|"예"| ready
    fingerprint -->|"아니요"| split["선택한 chunking 모듈: split_document()"]

    hasCache -->|"아니요"| search["WikipediaCollector.search(query, item_id)"]
    search --> select["ingestion.py: select_candidates()"]
    select --> fetch["WikipediaCollector.fetch(candidate, item_id, query)"]
    fetch --> save["cache.py: save_documents()"]
    save --> split
    split --> index["indexing.py: index_document_chunks(chunks, document_store)"]
    index --> success{"저장 확인이 성공했는가?"}
    success -->|"예"| mark["cache.py: mark_indexed()"]
    mark --> ready
    success -->|"아니요"| failure["실패 전달: 완료 상태를 기록하지 않음"]

    classDef ready fill:#e8f5e9,stroke:#2e7d32,color:#111;
    classDef pending fill:#fff3e0,stroke:#ef6c00,color:#111;
    class split,index ready;
    class ensure,prepared,keywords,exactName,cache,hasCache,fingerprint,search,select,fetch,save,mark pending;
```

이 그림은 검색어 하나를 처리하는 흐름입니다. 여러 검색어를 처리할 때는 후보·원문의 중복을 제거하고, 같은 `(item_id, document_id)`의 최신 전체 청크를 모아 색인해야 합니다. 후보 없음·자체 문서 없음·수집 실패도 서비스로 전달할 결과에 포함해야 하며, 성공한 수집으로 기록하면 안 됩니다.

| 순서 | 파일·함수 | 처리할 내용 | 현재 상태 |
| --- | --- | --- | --- |
| 1 | [ingestion.py](src/services/ingestion.py) `extract_keywords(item, question)` | `keyword_extraction.txt`로 검색어 생성, JSON 문자열 배열 검증, 항목 이름을 코드에서도 포함 | 미구현 |
| 2 | [cache.py](src/collectors/cache.py) `get_cached_documents(item_id, source_type, query)` | 저장한 원문 조회. `None`은 캐시 없음 | 미구현 |
| 3 | 색인 상태·지문 조회 처리 | 청킹·모델·컬렉션 세대와 현재 DB 준비 상태를 비교 | 조회용 함수와 반환 계약을 추가해야 함 |
| 4 | [wikipedia.py](src/collectors/wikipedia.py) `WikipediaCollector.search(query, item_id)` | 본문 다운로드 전 제목·요약·출처 후보 검색 | 미구현 |
| 5 | `ingestion.py::select_candidates(item, question, candidates)` | `candidate_selection.txt`로 후보 ID 선택 후 실제 후보 ID인지 검증 | 미구현 |
| 6 | `WikipediaCollector.fetch(candidate, item_id, query)` | 선별 문서의 본문과 출처를 `SourceDocument`로 반환 | 미구현 |
| 7 | `cache.py::save_documents(...)` | 원문 저장과 수집 상태 관리 | 미구현 |
| 8 | 선택한 청킹 모듈 `split_document(...)` | 원문의 출처·쪽 번호를 유지하며 `list[Chunk]` 생성 | 구현 |
| 9 | [indexing.py](src/vectorstore/indexing.py) `index_document_chunks(chunks, document_store)` | 임베딩·저장 확인 후 같은 문서의 오래된 청크 정리 | 구현 |
| 10 | `cache.py::mark_indexed(..., index_fingerprint)` | 실제 색인 성공 뒤 완료 상태 저장 | 미구현 |

`DocumentCollector`는 [src/collectors/base.py](src/collectors/base.py)의 `Protocol`입니다. `search()`와 `fetch()`의 계약을 선언하며 자체로 웹 검색을 실행하지 않습니다. 웹 수집을 연결할 때 [http.py](src/collectors/http.py)의 `create_http_client(settings, user_agent)`도 구현해야 합니다. 설정에는 타임아웃 15초, 최대 재시도 3회, 최소 호출 간격 1초가 있지만, 현재 HTTP 클라이언트는 그 정책을 적용하는 코드가 없는 상태입니다.

`is_primary=True`인 항목 자체 문서는 후보 선별과 최소 길이 규칙보다 우선해 포함한다는 계약이 있습니다. 프롬프트에 적는 것과 별도로 `select_candidates()`에서 이 규칙을 보장해야 합니다.

웹 수집 대신 제공 문서를 사용할 경우, 구현된 [local_files.py](src/collectors/local_files.py)의 `load_document_bundle(path, item_id)` 또는 `load_pdf(path, item_id, ...)`를 연결할 수 있습니다. 자동 대체 분기는 아직 없습니다. PDF의 `load_pdf()`는 내부에서 [pdf_text.py](src/collectors/pdf_text.py)의 `extract_pdf_pages()`를 호출하며, 기존 텍스트 추출·OCR 캐시를 재사용합니다. 이 PDF 캐시는 검색어별 수집·색인 완료 캐시와 별개의 기능입니다.

### 5.3 새 문서를 색인할 때의 모델별 분기

| 사전 색인 백엔드 | 재사용할 청킹 함수 | 색인 대상 |
| --- | --- | --- |
| API | `src/vectorstore/chunking.py::split_document()` | API 버전 `create_stores()`의 두 번째 반환값 |
| BGE-M3 | `src/vectorstore/chunking_bge_m3.py::split_document()` | BGE-M3 버전의 두 번째 반환값. 글자 수 분할 후 모델 토큰 한도 검증 |
| E5-base | `src/vectorstore/chunking_e5_base.py::split_document()` | E5 버전의 두 번째 반환값. 접두사 포함 512토큰에 맞춰 분할 길이 조정 |

`index_document_chunks()`에는 같은 문서의 PDF 모든 페이지를 포함한 최신 청크 전체를 전달해야 합니다. 이 함수는 전달한 문서 그룹 안에서 기존에만 있던 청크를 정리하므로, 일부 페이지만 주면 다른 페이지가 오래된 청크로 판단될 수 있습니다. 이 규칙은 런타임 추가 수집에서도 동일합니다.

현재 반환값은 저장 확인한 청크 수입니다. 부분 실패 시 전체 작업을 한 번에 되돌리는 트랜잭션은 없으므로 성공한 범위만 일부 남을 수 있으며, 같은 전체 입력으로 재시도하도록 연결해야 합니다. 같은 문서를 동시에 색인하는 실행도 현재 지원하지 않습니다.

## 6. LangGraph가 실행 순서를 관리하는 방법

### 6.1 `build_graph()`에 실제로 구현된 연결

[src/rag/graph.py](src/rag/graph.py)의 `build_graph()`에는 다음 구성이 실제로 들어 있습니다.

| 코드의 호출 | 의미 |
| --- | --- |
| `StateGraph(RAGState)` | 노드가 주고받는 상태의 구조 지정 |
| `add_node("retrieve", retrieve)` | `src/rag/nodes.py::retrieve`를 검색 노드로 등록 |
| `add_node("generate", generate)` | 같은 파일의 `generate`를 생성 노드로 등록 |
| `add_edge(START, "retrieve")` | 실행을 시작하면 검색 노드로 이동 |
| `add_edge("retrieve", "generate")` | 검색이 끝나면 생성 노드로 이동 |
| `add_edge("generate", END)` | 생성이 끝나면 그래프 실행 종료 |
| `compile()` | 실행 가능한 그래프 객체 반환 |

```mermaid
flowchart LR
    startState(("START")) --> retrieveNode["nodes.py: retrieve(state)"]
    retrieveNode --> generateNode["nodes.py: generate(state)"]
    generateNode --> endState(("END"))

    inputState["item_id, question, history"] -.-> retrieveNode
    retrieveNode -.-> evidenceState["evidence 갱신"]
    evidenceState -.-> generateNode
    generateNode -.-> outputState["answer, cited_evidence, notices 갱신"]

    classDef pending fill:#fff3e0,stroke:#ef6c00,color:#111;
    classDef data fill:#e3f2fd,stroke:#1565c0,color:#111;
    class retrieveNode,generateNode pending;
    class inputState,evidenceState,outputState data;
```

간선 구성은 구현되어 있지만 두 노드의 본문은 미구현입니다. 필요한 패키지로 그래프를 만들더라도 현재 `invoke()`를 실행하면 첫 `retrieve()`에서 `NotImplementedError`가 발생합니다. `generate()`까지 성공적으로 진행하는 상태가 아닙니다.

문서 수집과 색인은 그래프 **호출 전** `services/ingestion.py`가 조율하는 설계입니다. 그래프 자체는 검색과 생성 두 노드만 유지합니다. 조건부 간선, 자동 재검색 반복, 체크포인터, 스트리밍 처리도 현재 `build_graph()`에 없습니다.

### 6.2 노드들이 공유하는 `RAGState`

[src/rag/state.py](src/rag/state.py)의 `RAGState`는 다음 필드를 선언합니다.

| 필드 | 타입 | 설정할 시점 | 사용 목적 |
| --- | --- | --- | --- |
| `item_id` | `str` | `answer_question()`이 초기 상태를 만들 때 | 검색 범위를 선택 항목에 고정 |
| `question` | `str` | 초기 상태 생성 | 외부 문서 검색과 답변 생성의 현재 질문 |
| `history` | `list[dict[str, str]]` | 초기 상태 생성 | 해당 항목의 이전 대화 맥락 |
| `evidence` | `list[Evidence]` | `retrieve()` 이후 | 번호와 출처를 가진 검색 근거 |
| `answer` | `str` | `generate()` 이후 | 사용자에게 전달할 답변 |
| `cited_evidence` | `list[Evidence]` | 생성 뒤 인용 검증 | 답변에서 실제 참조한 근거 |
| `notices` | `list[str]` | 준비 상태·검색·생성 결과 처리 | 근거 부족, 인용 없음 등 안내 |

초기 상태의 형태는 아래처럼 구성할 수 있습니다. 실제 서비스 구현이 아닌 입력 형태 예시입니다.

```python
initial_state = {
    "item_id": selected_item_id,
    "question": question,
    "history": history,
    "evidence": [],
    "answer": "",
    "cited_evidence": [],
    "notices": [],
}
```

`TypedDict(total=False)`는 필드 생략을 허용하는 타입 선언입니다. 위의 빈 목록·빈 문자열을 자동으로 넣거나 입력을 런타임에서 검증하는 코드는 아닙니다. 각 노드는 변경한 필드만 반환할 수 있고, `notices`를 누적하려면 기존 목록과 새 안내를 합치는 처리를 명시해야 합니다. 현재 상태 선언에 목록 자동 누적 규칙은 없습니다.

### 6.3 아직 연결되지 않은 의존성

현재 함수 시그니처를 보면 구현할 지점이 드러납니다.

| 현재 시그니처 | 본문 구현에 추가로 필요한 정보 |
| --- | --- |
| `build_graph()` | 노드가 사용할 저장소, 설정, 생성 클라이언트 |
| `retrieve(state)` | `settings`, `item_store`, `document_store` |
| `retrieve_evidence(item_id, question, settings)` | 실제 저장소 객체 두 개 |
| `generate(state)` | 선택한 `DomainItem`, 도메인 역할, 생성 클라이언트 |
| `ensure_documents_indexed(item, question)` | 백엔드, 수집기, 캐시, 청킹 설정, 문서 저장소 |

`RAGState`에는 저장소·클라이언트·도메인 설정이 들어 있지 않습니다. [nodes.py](src/rag/nodes.py)의 모듈 설명도 외부 I/O 의존성을 서비스에서 주입하도록 명시합니다.

연결할 때는 서비스가 준비한 의존성을 노드 함수에 전달할 구조를 정해야 합니다. 예를 들어 그래프 구성 시 저장소와 클라이언트를 참조하는 노드 래퍼를 등록할 수 있습니다. **현재 `build_graph()`가 그런 인자를 받는 것은 아닙니다.** 재사용할 자원과 질문마다 달라지는 상태를 구분한 뒤 함수 시그니처 또는 그래프 구성 방식을 함께 수정해야 합니다.

## 7. `retrieve()`: 어떤 근거를 어떻게 찾는가

### 7.1 RAG1과 RAG2를 함께 사용하는 이유

| 구분 | RAG1 항목 저장소 | RAG2 문서 저장소 |
| --- | --- | --- |
| 사전 저장 단위 | 항목 하나당 검색 텍스트 하나 | 외부 문서의 청크 |
| 채팅에서의 조회 기준 | 선택한 `item_id`와 같은 레코드 | 선택 항목으로 범위를 제한한 질문 유사도 |
| 질의 임베딩 | ID 조회 자체에는 필요 없음 | 질문을 벡터로 바꾸는 데 필요 |
| 답변에 포함할 역할 | 선택한 항목의 기본 사실 | 질문과 관련된 상세 원문 |
| 기본 근거 수 계약 | 선택 항목 1개를 반드시 확보 | 최대 `top_k`개, 현재 설정은 5 |

RAG1에서 “질문과 가장 비슷한 식물”을 다시 고르는 흐름으로 만들면 사용자가 선택한 항목과 답변 대상이 달라질 수 있습니다. 채팅에서는 선택 항목을 ID로 고정하고, RAG2의 문서 검색에도 같은 `item_id` 필터를 적용하는 계약입니다. 여러 항목 중 후보를 찾는 기능은 10절의 조건 탐색입니다.

### 7.2 검색 세부 흐름

```mermaid
flowchart TD
    node["nodes.py: retrieve(state)"] --> retrieval["retrieval.py: retrieve_evidence(item_id, question, settings)"]
    retrieval --> metadata["item_store.get(): 선택 item_id 조회"]
    metadata --> exists{"선택 항목 메타데이터가 있는가?"}
    exists -->|"없음"| missing["서비스에 색인 필요 상태 전달 - 연결 필요"]
    exists -->|"있음"| fixed["선택 항목의 고정 근거 구성"]
    fixed --> query["document_store의 질문 임베딩과 유사도 검색"]
    query --> filter["item_id 범위 안에서 외부 청크 최대 top_k개"]
    filter --> merge["메타데이터 우선 보존 후 외부 청크 병합"]
    merge --> deduplicate["동일 청크 ID와 정규화한 본문 중복 제거"]
    deduplicate --> number["1부터 Evidence.number 부여"]
    number --> output["retrieve()가 evidence 필드 반환"]
    output --> generate["다음 generate(state)에서 사용"]
```

호출 책임은 다음처럼 연결합니다.

1. `nodes.py::retrieve(state)`가 상태에서 `item_id`와 `question`을 읽습니다.
2. `retrieval.py::retrieve_evidence(item_id, question, settings)`에 검색을 맡깁니다.
3. 준비한 첫 번째 저장소에서 선택 항목의 본문·메타데이터를 읽습니다.
4. 두 번째 저장소에서 질문을 임베딩하고 `item_id`를 제한해 검색합니다.
5. 저장소 결과를 공통 `Chunk`·`SourceRef` 형식으로 복원합니다.
6. 항목 근거를 우선 보존하며 중복을 제거하고 번호를 부여합니다.
7. `list[Evidence]`를 반환하고 검색 노드는 `evidence`를 갱신합니다.

아래는 저장소를 연결할 때의 호출 예입니다. 저장소의 `get()`과 `similarity_search()` 사용은 기존 색인 코드와 테스트에도 나타나지만, **이 코드는 아직 `retrieval.py`의 본문에 들어 있지 않습니다.**

```python
# ID로 가져오는 RAG1 고정 근거
item_result = item_store.get(
    ids=[item_id],
    include=["documents", "metadatas"],
)

# 선택한 항목의 문서만 대상으로 하는 RAG2 검색
document_results = document_store.similarity_search(
    question,
    k=settings["retrieval"]["top_k"],
    filter={"item_id": item_id},
)
```

`similarity_search()`는 저장소에 연결한 임베딩 객체를 사용하도록 구성됩니다. API 저장소이면 API 방식, BGE-M3/E5 저장소이면 해당 로컬 모델로 같은 질문을 임베딩합니다. 사전 색인한 문서 벡터는 재사용하고, 이번 질문에 대한 질의 벡터를 계산하는 구조입니다.

### 7.3 저장된 레코드를 `Evidence`로 복원할 때

`indexing.py`는 `SourceRef`를 Chroma에 저장할 때 `source_type`, `source_title`, `source_uri`, 선택적인 `page`로 평탄화합니다. 검색 결과를 화면까지 전달하려면 이 필드들로 `SourceRef`를 다시 구성해야 합니다.

| 저장소 결과 | 검색 계층이 복원할 내용 |
| --- | --- |
| RAG1의 ID | 해당 `item_id`. 색인 시 항목 ID가 레코드 ID로 사용됨 |
| RAG1의 본문 | `build_item_text()`로 만든 항목 검색 텍스트 |
| RAG1의 출처 필드 | 원래 항목 데이터에 지정된 `SourceRef` |
| RAG2의 `chunk_id`, `document_id`, `item_id`, `chunk_index` | `Chunk`의 식별 정보 |
| RAG2의 검색 본문 | `Chunk.text` |
| RAG2의 `query`, `collected_at`, 출처 필드 | 수집 정보와 `Chunk.source` |

RAG1 레코드에는 RAG2와 달리 `document_id`, `chunk_index`가 저장되지 않습니다. 반면 `Evidence.chunk`의 타입은 두 경우 모두 `Chunk`입니다. 따라서 **항목 메타데이터를 `Chunk`로 감싸는 변환 규칙도 검색 구현에서 필요합니다.** 예를 들어 `chunk_id=item_id`, `document_id="item-metadata:" + item_id`, `chunk_index=0`으로 구성할 수 있습니다. 이는 구현 제안이며 현재 확정된 변환 함수는 없습니다.

저장소가 RAG1이라는 이유만으로 실제 출처 유형을 임의로 바꾸지 않습니다. 출처는 저장된 `source_type`·URI·제목을 보존하고, 컬렉션의 역할과 원래 출처를 구분합니다. PDF의 `page`는 원본의 1부터 시작하는 쪽 번호를 유지합니다.

현재 `top_k=5`이므로 전체 근거의 상한은 **항목 근거 1개 + 외부 근거 최대 5개 = 최대 6개**입니다. 외부 검색 결과가 적거나 중복이 제거되면 실제 수는 줄어듭니다. 검색 점수 임계값이나 재순위화 모델은 현재 구현되어 있지 않습니다.

`settings.json`의 `search_type` 기본값은 `similarity`입니다. `fetch_k=30`, `lambda_mult=0.5`는 선택 기능인 MMR 검색을 연결할 때 사용할 설정입니다. 설정이 있다는 사실만으로 MMR 분기가 이미 동작하지는 않습니다.

`retrieve_evidence()`의 현재 시그니처는 `history`를 받지 않습니다. “그럼 겨울에는요?” 같은 후속 질문의 검색어를 대화 기록으로 풀어 쓰는 기능은 별도 설계가 필요합니다. 생성 프롬프트에 기록을 전달하는 것만으로 검색 질의까지 자동으로 재작성되지는 않습니다.

## 8. `generate()`: 근거를 답변과 출처로 바꾸는 과정

### 8.1 프롬프트 작성부터 인용 검증까지

```mermaid
sequenceDiagram
    participant Node as rag/nodes.py
    participant Prompt as rag/prompts.py
    participant File as answer_generation.txt
    participant LLM as 생성용 LLM
    participant Citation as rag/citations.py

    Node->>Node: 항목, 질문, 기록, 번호 있는 근거를 문자열로 구성
    Node->>Prompt: render_prompt(name, expert_role, item, question, history, evidence)
    Prompt->>File: 템플릿 파일 읽기
    File-->>Prompt: 변수 치환 전 텍스트
    Prompt-->>Node: 값을 치환한 생성 프롬프트
    Node->>LLM: 프롬프트로 답변 요청 - 호출부 구현 필요
    LLM-->>Node: [근거 N]을 포함한 답변 문자열
    Node->>Citation: select_cited_evidence(answer, evidence)
    alt 답변의 인용 번호가 유효함
        Citation-->>Node: 실제 인용된 Evidence 목록
        Node->>Node: answer, cited_evidence, notices 반환
    else 존재하지 않는 번호를 사용함
        Citation-->>Node: 검증 실패 - 오류 계약 구현 필요
        Node->>Node: 검증 실패를 안내로 전달하도록 처리
    else 인용이 없음
        Citation-->>Node: 빈 목록
        Node->>Node: 인용 없음 안내 포함
    end
```

### 8.2 프롬프트에는 무엇이 들어가는가

구현된 [src/rag/prompts.py](src/rag/prompts.py)의 함수는 다음과 같습니다.

```text
render_prompt(name: str, **values: str) -> str
```

이 함수는 프로젝트의 `prompts/`에서 텍스트를 읽고 `string.Template.substitute()`로 `$변수`를 치환합니다. JSON 예시의 중괄호를 Python 포맷 문자열로 해석하지 않습니다. 프롬프트 파일명은 코드가 지정하는 값이고, 필요한 치환 변수가 빠지면 서비스가 처리해야 할 오류가 됩니다.

| [answer_generation.txt](prompts/answer_generation.txt)의 변수 | 입력할 값 | 공급 위치 |
| --- | --- | --- |
| `$expert_role` | 서비스의 전문가 역할 | `load_domain()` 결과 |
| `$item` | 선택 항목 이름·속성 등 문맥 | 서비스가 확인한 `DomainItem` |
| `$question` | 이번 질문 | `RAGState.question` |
| `$history` | 선택 항목의 이전 대화 | `RAGState.history` |
| `$evidence` | 번호·출처 유형·제목·URI·본문이 있는 근거 목록 | `RAGState.evidence` |

현재 템플릿은 제공한 근거만 사용하고, 확인할 수 없으면 확인되지 않는다고 답하며, 주요 사실 주장에 `[근거 N]`을 붙이도록 지시합니다. 이전 대화는 질문의 맥락을 파악하는 용도입니다. 이전 답변에 있다는 이유만으로 새로운 사실의 출처가 되지는 않습니다.

`render_prompt()`는 텍스트를 만드는 함수입니다. LLM 호출·JSON 결과 검증·인용 검증을 대신 수행하지 않습니다.

### 8.3 임베딩 모델과 답변 생성 모델

| 구분 | 하는 일 | 현재 구현 |
| --- | --- | --- |
| 임베딩 모델 | 문서와 질문을 검색용 숫자 벡터로 변환 | `store.py`, `store_bge_m3.py`, `store_e5_base.py`에 구현 |
| 생성 모델 | 제공한 근거와 질문을 읽고 답변 문장 작성 | 서비스용 클라이언트와 호출부 미구현 |

`.env.example`에는 `CHAT_MODEL`이 있지만, 앱이나 `nodes.py`에서 이를 읽어 생성 클라이언트를 만드는 코드는 없습니다. [scripts/check_gms.py](scripts/check_gms.py)의 `main()`에는 별도 API 연결 확인용 `client.responses.create()`가 있으며 모델명을 직접 지정합니다. 이 스크립트는 `app.py`나 그래프가 자동으로 호출하는 코드가 아닙니다.

따라서 BGE-M3 또는 E5로 문서 검색을 로컬에서 처리해도, 답변 생성 경로가 자동으로 로컬 LLM로 구성되는 것은 아닙니다. 생성 백엔드와 모델을 별도로 연결해야 합니다.

### 8.4 실제로 인용한 근거만 선택하기

[src/rag/citations.py](src/rag/citations.py)의 예정된 진입점은 다음과 같습니다.

```text
select_cited_evidence(answer: str, evidence: list[Evidence]) -> list[Evidence]
```

검색 결과에 1~6번 근거가 있고 답변이 `[근거 1]`, `[근거 4]`를 사용했다면, 화면에 보낼 목록은 1번과 4번입니다. 원래 번호를 유지해야 본문의 인용과 출처 카드가 대응합니다. 화면용 목록을 다시 1번·2번으로 매기면 안 됩니다.

| 생성 결과 | 필요한 처리 |
| --- | --- |
| 존재하는 번호만 인용 | 해당 `Evidence`만 선별하여 반환 |
| 같은 번호를 여러 번 인용 | 출처 카드는 한 번 표시하도록 선별 |
| 존재하지 않는 번호 인용 | 인용 검증 실패 처리. 정상적인 근거 답변으로 표시하지 않음 |
| 인용 없음 | 빈 근거 목록과 별도 안내 전달 |
| 근거가 질문에 충분하지 않음 | 제공한 문서에서 확인할 수 없다는 답변 처리 |

현재 `select_cited_evidence()`의 본문은 미구현이며, 오류 타입도 정해져 있지 않습니다. 번호 검증을 구현하더라도 **그 번호가 존재한다는 확인과 문장이 원문에 의해 뒷받침되는지의 확인은 서로 다른 작업**입니다. 현재 코드에 의미 수준의 인용 검증기가 구현되어 있지는 않습니다.

## 9. 답변이 화면으로 돌아오는 경로와 대화 기록

### 9.1 최종 상태를 `ChatResponse`로 포장

생성 노드가 반환한 최종 상태를 `answer_question()`에서 다음 계약으로 묶어 UI에 반환하도록 연결합니다. [src/models.py](src/models.py)의 자료형 자체는 이미 구현되어 있습니다.

```python
@dataclass(frozen=True)
class ChatResponse:
    answer: str
    cited_evidence: list[Evidence]
    notices: list[str]
```

```mermaid
flowchart TD
    finalState["그래프 최종 RAGState"] --> chat["services/chat.py: ChatResponse 구성"]
    chat --> ui["ui/layout.py: 응답 수신"]
    ui --> history["해당 사용자의 histories[item_id] 갱신"]
    history --> renderer["ui/components.py: render_response(response)"]
    renderer --> answer["response.answer: 답변 본문"]
    renderer --> citations["response.cited_evidence: 사용한 출처 카드"]
    renderer --> notices["response.notices: 근거와 처리 상태 안내"]
    citations --> source["Evidence.chunk.source: 제목, 유형, URI, 쪽 번호"]
```

`render_response()`는 반환된 출처 정보를 표시하는 역할입니다. 출처를 찾기 위해 PDF를 다시 읽거나 새로운 검색을 실행하는 단계가 아닙니다. 검색할 때 확보한 `SourceRef`가 `Chunk` → `Evidence` → `ChatResponse`를 거쳐 그대로 전달되는 구조입니다.

`ChatResponse`에는 현재 선택 항목 ID나 전체 대화가 들어 있지 않습니다. UI는 요청 때 선택한 `item_id`를 기억해 응답을 그 항목의 기록에 저장해야 합니다.

### 9.2 사용자별·항목별 대화 분리

[src/ui/session.py](src/ui/session.py)의 모듈 계약은 사용자 세션 안에 `histories[item_id]`를 두고, 조건 탐색으로 항목을 바꾸면 `selected_item_id`만 변경하는 것입니다.

```mermaid
flowchart TD
    userSession["사용자 A의 세션"] --> selected["selected_item_id"]
    userSession --> histories["histories"]
    histories --> itemOne["첫 번째 식물 ID의 대화 목록"]
    histories --> itemTwo["두 번째 식물 ID의 대화 목록"]
    selected --> getter["get_history(session, item_id)"]
    itemOne -.-> getter
    itemTwo -.-> getter
    getter --> chat["answer_question(): 선택한 항목의 기록만 전달"]

    anotherSession["사용자 B의 별도 세션"] --> anotherHistory["사용자 B의 histories"]
```

화면 동작 예시는 다음과 같습니다.

1. 첫 번째 식물에서 질문하면 그 식물 ID의 대화 목록을 사용합니다.
2. 두 번째 식물로 바꾸면 두 번째 식물의 기록을 조회합니다.
3. 첫 번째 식물로 돌아오면 기존 첫 번째 식물 기록을 다시 표시합니다.
4. 다른 사용자의 기록은 별도 세션에 있으므로 함께 조회하지 않습니다.

현재는 `get_history()`만 미구현 함수로 선언되어 있습니다. 세션 초기화, 기록 추가·초기화 함수, 출처 카드의 과거 응답 저장 형식은 없습니다. 선언된 `history` 타입은 `list[dict[str, str]]`이므로 과거 `ChatResponse` 전체를 보관하려면 별도의 응답 보관 구조도 설계해야 합니다.

서버 재시작이나 세션 종료 이후에도 대화를 복원하는 DB 저장 기능, LangGraph 체크포인터는 현재 없습니다. `history`를 외부에서 명시적으로 전달하는 계약입니다.

## 10. 채팅 이외의 사용자 동작

### 10.1 자연어 조건으로 식물 찾기

진입점은 [src/services/discovery.py](src/services/discovery.py)의 `discover_items(conditions: str) -> list[DomainItem]`입니다. 아직 미구현이며 다음 순서로 연결할 책임이 정의되어 있습니다.

```mermaid
flowchart TD
    input["사용자가 자연어 조건 입력"] --> ui["ui/layout.py: 조건 탐색 이벤트"]
    ui --> discover["services/discovery.py: discover_items(conditions)"]
    discover --> candidates["RAG1 메타데이터에서 후보 검색"]
    candidates --> prompt["rag/prompts.py: render_prompt(condition_filter.txt, ...)"]
    prompt --> llm["LLM: item_ids JSON 생성"]
    llm --> verify["후보 ID 포함 여부와 실제 속성으로 조건 검증"]
    verify --> items["list[DomainItem] 반환"]
    items --> select["사용자가 결과 항목 선택"]
    select --> session["selected_item_id 변경"]
    session --> chat["같은 item_id의 일반 채팅 경로로 연결"]
```

여기서는 여러 항목 중에서 찾으므로 RAG1의 후보 검색이 필요합니다. 채팅의 고정 ID 조회와 목적이 다릅니다. [condition_filter.txt](prompts/condition_filter.txt)는 `$expert_role`, `$conditions`, `$candidates`를 받고 `{"item_ids": [...]}` 형태를 요구합니다.

LLM이 고른 ID가 실제 후보에 있는지 확인하고, 후보의 속성으로 조건 충족을 확인할 수 없는 항목은 제외해야 합니다. 저장소에 `None` 속성이 생략되어 있다는 이유로 독성 없음·관리 쉬움 등의 값으로 바꾸면 안 됩니다. 조건 탐색 결과의 화면 선택은 별도의 새 대화를 만들기보다 같은 `item_id`의 세션 기록으로 연결하는 계약입니다.

### 10.2 도메인 특화 기능

진입점은 [src/services/domain_feature.py](src/services/domain_feature.py)의 `run_domain_feature(item_id: str, request: str) -> ChatResponse`입니다.

```mermaid
flowchart LR
    ui["ui/layout.py: 특화 기능 요청"] --> feature["run_domain_feature(item_id, request)"]
    feature --> config["load_domain(): feature_instruction 확인"]
    config --> evidence["공통 문서 준비와 근거 검색 재사용"]
    evidence --> prompt["render_prompt(domain_feature.txt, ...)"]
    prompt --> llm["생성용 LLM 호출"]
    llm --> citations["select_cited_evidence()"]
    citations --> response["ChatResponse 반환"]
    response --> render["render_response()"]
```

[domain_feature.txt](prompts/domain_feature.txt)는 역할, 기능 지시문, 사용자 요청, 항목, 근거를 받습니다. 현재 `config/domain.json`의 `name`과 `feature_name`은 `미정`, `feature_instruction`은 빈 문자열입니다. 식물 데이터가 준비되어 있어도 특화 기능의 내용이 자동으로 정해지는 것은 아닙니다.

위 그림은 공통 근거 처리와 인용 계약을 재사용하는 설계입니다. 현재 `run_domain_feature()`가 `answer_question()`을 호출하거나 기본 그래프의 프롬프트를 교체하는 구현은 없습니다. 어떤 기능을 제공할지 결정한 뒤 생성 경로의 재사용 방식을 연결해야 합니다.

## 11. 실행 중 데이터가 바뀌는 형태와 보관 위치

### 11.1 원문에서 출처 카드까지

```mermaid
flowchart TD
    itemJson["items.json"] --> domainItem["DomainItem"]
    domainItem --> itemText["build_item_text(): 항목 검색 텍스트"]
    itemText --> itemRecord["RAG1: 본문과 평탄화한 출처"]

    original["PDF, 웹 문서, 제공 문서 묶음"] --> sourceDocument["SourceDocument"]
    sourceDocument --> split["split_document()"]
    split --> chunk["Chunk: 본문, 식별자, SourceRef"]
    chunk --> index["index_document_chunks()"]
    index --> documentRecord["RAG2: 본문, 벡터, 평탄화한 메타데이터"]

    itemRecord --> restore["retrieve_evidence(): 공통 Chunk 형식 복원 - 구현 필요"]
    documentRecord --> restore
    restore --> evidence["Evidence: 이번 요청의 번호와 Chunk"]
    evidence --> state["RAGState.evidence"]
    state --> generate["generate(): 답변 생성과 인용 검증"]
    generate --> response["ChatResponse: 답변과 인용한 Evidence"]
    response --> card["출처 카드: SourceRef의 제목, 유형, URI, page"]
```

`Evidence.number`는 이번 답변 안에서 쓰는 인용 번호입니다. DB의 영구 ID가 아닙니다. 반대로 `item_id`, `document_id`, `chunk_id`는 데이터와 출처의 연결을 유지하기 위한 식별자입니다.

| 자료형 | 정의된 주요 필드 | 사용하는 단계 |
| --- | --- | --- |
| `DomainItem` | `item_id`, `title`, `summary`, `attributes`, `source` | 항목 선택, 검색어 추출, 프롬프트의 항목 문맥 |
| `DocumentCandidate` | `candidate_id`, `title`, `summary`, `source`, `is_primary` | 원문 다운로드 전 후보 선별 |
| `SourceDocument` | `document_id`, `item_id`, `content`, `source`, `query`, `collected_at`, `is_primary` | 원문 수집과 청킹 입력 |
| `Chunk` | `chunk_id`, `document_id`, `item_id`, `text`, `source`, `chunk_index`, `query`, `collected_at` | 색인 단위와 검색 결과의 공통 형태 |
| `SourceRef` | `source_type`, `title`, `uri`, `page` | 원문 출처 보존과 출처 카드 표시 |
| `Evidence` | `number`, `chunk` | 번호가 붙은 답변 근거 |
| `ChatResponse` | `answer`, `cited_evidence`, `notices` | 서비스에서 화면으로 반환하는 결과 |

이 자료형은 모두 [src/models.py](src/models.py)에 정의되어 있습니다. 자료형 정의만으로 저장소 결과 변환이나 직렬화가 자동 구현되지는 않습니다.

### 11.2 무엇이 디스크에 남는가

| 위치 | 보관할 내용 | 현재 구현과 런타임 연결 |
| --- | --- | --- |
| `data/raw/items.json` | 식물 메타데이터 원본 | 파일을 읽는 로더 구현. 이 작업 사본에는 실제 파일 없음 |
| `data/raw/documents/` | PDF 등 원문 | 로컬 PDF 로딩 구현. 현재 앱 시작 시 자동으로 읽지 않음 |
| `data/processed/documents/` | 청킹 결과를 확인할 JSON | 청킹 단독 명령의 출력 위치. 일반 질문의 검색 입력은 Chroma |
| `storage/chroma/` | 본문·메타데이터·벡터가 있는 컬렉션 | 영속 저장 연결 구현. 이 작업 사본에는 `.gitkeep`만 있음 |
| `storage/cache/` | PDF 텍스트 추출 캐시, 향후 수집·색인 상태 | PDF 추출 캐시는 구현. `collectors/cache.py`의 검색어별 캐시는 미구현 |
| `storage/models/` | 로컬 임베딩 모델·토크나이저 캐시 | BGE-M3/E5 코드가 사용하는 경로. 첫 다운로드 시 생성될 수 있음 |
| `storage/logs/` | 운영 기록용 설정 경로 | 런타임 파일 로그 기록은 아직 연결되지 않음 |
| 사용자 세션 | 항목별 대화와 현재 선택 항목 | 보관 책임만 정의되어 있고 세션 함수는 미구현 |
| 요청 메모리 | 현재 상태, 검색 근거, 최종 응답 | 요청마다 구성할 데이터 |

일반 질문을 처리할 때 `pdf_chunks.json`을 매번 읽거나 전체 PDF를 다시 청킹할 필요는 없습니다. 새 원문을 추가하거나 색인을 갱신하는 분기에서만 로더·청킹·색인을 사용하도록 연결합니다.

## 12. 정상 경로 이외의 반환과 실패 처리

다음은 함수 계약과 기존 구현을 기준으로 서비스에 연결할 처리입니다. 예외를 `ChatResponse.notices`로 변환하는 공통 처리도 아직 없습니다.

| 상황 | 발생하거나 확인할 위치 | 서비스·화면에서 필요한 처리 | 현재 상태 |
| --- | --- | --- | --- |
| 선택한 항목이 없음, 질문이 비어 있음 | `render_app()` / `answer_question()` | 입력을 보완하도록 안내하고 요청 실행을 막음 | 연결 필요 |
| 항목 JSON 없음·필수 필드 오류·최소 건수 부족 | `load_items()` | 시작 준비 실패 안내 | 로더 오류 발생 구현, UI 변환 필요 |
| API 키 누락·잘못된 API 주소 | `store.py::_embedding_settings()` | 설정 필요 안내 | 검사 구현, UI 변환 필요 |
| 패키지 없음·CUDA 사용 불가 | 선택한 `create_stores()` / `create_embeddings()` | 선택한 실행 환경 준비 안내 | 검사 구현, UI 변환 필요 |
| 컬렉션 모델 정보 불일치 | `_check_embedding_identity()` | 해당 모델의 별도 컬렉션·재색인 필요 안내 | 검사 구현, UI 변환 필요 |
| 컬렉션은 있지만 선택 항목 색인 없음 | `retrieve_evidence()`의 RAG1 ID 조회 | 근거가 준비되지 않았다는 상태 반환 | 검색·안내 구현 필요 |
| 외부 문서 검색 결과 없음 | `retrieve_evidence()` | 확보한 항목 근거로 답할 수 있는지 확인하고 부족하면 확인 불가 응답 | 구현 필요 |
| 원문 수집 실패·후보 없음 | `ensure_documents_indexed()` | 실패를 완료로 기록하지 않음. 기존 근거로 계속할 수 있는 정책은 명시적으로 결정 | 구현 필요 |
| 청크 저장 도중 실패 | `index_document_chunks()` | 성공 처리하지 않고 같은 전체 입력 재시도 가능 상태 유지 | 저장 검증 구현, 서비스 연결 필요 |
| E5 질문 입력 한도 초과 | 내부 `LengthCheckedE5Embeddings.embed_query()` | 질문을 줄여 입력하도록 안내 | 길이 검사 구현, UI 변환 필요 |
| 생성 API 호출 실패·응답 형식 오류 | `generate()` 또는 수집 서비스의 LLM 호출부 | 정상 답변과 구분되는 실패 안내 | 호출부·처리 미구현 |
| 없는 근거 번호·인용 없음 | `select_cited_evidence()` / `generate()` | 검증 실패 또는 인용 없음 안내 | 미구현 |

기본 그래프에는 `retrieve → generate`의 고정 간선만 있습니다. 검색 결과 부족을 처리하려면 노드가 상태에 안내를 남기고 생성 노드가 정해진 응답을 만들거나, 실행 오류를 서비스가 받아 `ChatResponse`로 변환하도록 구현해야 합니다. 현재 그래프가 오류를 자동으로 복구하거나 재검색하는 구조는 아닙니다.

`ui/components.py`의 계약상 사용자에게는 처리 단계와 결과에 필요한 안내를 표시합니다. API 키·전체 프롬프트·오류 추적 정보는 화면에 표시하지 않습니다. `requires_disclaimer`는 현재 `null`, `disclaimer`는 빈 문자열이므로 도메인별 안내 문구도 확정해야 합니다.

## 13. 선택 기능: 별도 웹 화면과 API를 실행할 경우

현재 기본 진입점은 Streamlit의 `app.py`입니다. [extensions/api/main.py](extensions/api/main.py)의 `create_app()`은 미구현이며, [extensions/README.md](extensions/README.md)의 API 경로는 계약 초안입니다.

```mermaid
flowchart LR
    frontend["extensions/frontend: 웹 화면"] --> api["extensions/api/main.py: create_app()으로 구성할 API"]
    api -->|"POST /chat"| chat["services/chat.py: answer_question()"]
    api -->|"POST /discover"| discover["services/discovery.py: discover_items()"]
    api -->|"POST /feature"| feature["services/domain_feature.py: run_domain_feature()"]
    chat --> rag["같은 수집 준비와 RAG 실행"]
    rag --> response["ChatResponse를 API 응답으로 변환"]
    response --> frontend
```

구현 후의 예정 실행 명령은 다음과 같습니다. **현재는 `create_app()`에서 `NotImplementedError`가 발생하므로 이 명령으로 동작하는 API가 제공되지는 않습니다.**

```powershell
uvicorn extensions.api.main:create_app --factory
```

API를 추가해도 검색·생성·인용 검증은 `src/services/` 이하를 재사용합니다. 초안의 `/chat` 요청은 `item_id`, `question`, 해당 항목의 `history`를 받고, 응답은 답변·실제 인용 출처·안내를 전달합니다. 서버가 대화를 영속 저장하도록 확장하려면 사용자·세션 식별 계약도 추가해야 합니다.

## 14. 구현을 이어갈 때 찾아갈 파일과 연결 순서

### 14.1 사용자 요청 기준 파일 지도

| 처리 단계 | 파일 | 핵심 함수·클래스 | 현재 앱 연결 상태 |
| --- | --- | --- | --- |
| 프로그램 진입 | [app.py](app.py) | `__main__`에서 `render_app()` 호출 | 연결됨 |
| 화면 구성 | [src/ui/layout.py](src/ui/layout.py) | `render_app()` | 준비 안내만 구현 |
| 항목별 기록 조회 | [src/ui/session.py](src/ui/session.py) | `get_history()` | 미구현 |
| 질문 처리 조율 | [src/services/chat.py](src/services/chat.py) | `answer_question()` | 미구현 |
| 문서 준비 | [src/services/ingestion.py](src/services/ingestion.py) | `ensure_documents_indexed()`, `extract_keywords()`, `select_candidates()` | 미구현 |
| 웹 후보·본문 수집 | [src/collectors/wikipedia.py](src/collectors/wikipedia.py) | `WikipediaCollector.search()`, `.fetch()` | 미구현 |
| 원문·색인 상태 캐시 | [src/collectors/cache.py](src/collectors/cache.py) | `get_cached_documents()`, `save_documents()`, `mark_indexed()` | 미구현 |
| 실행 순서 구성 | [src/rag/graph.py](src/rag/graph.py) | `build_graph()` | 구성 구현, 앱 호출 없음 |
| 검색 노드 | [src/rag/nodes.py](src/rag/nodes.py) | `retrieve()` | 미구현 |
| 두 저장소 검색·병합 | [src/rag/retrieval.py](src/rag/retrieval.py) | `retrieve_evidence()` | 미구현 |
| 생성 노드 | [src/rag/nodes.py](src/rag/nodes.py) | `generate()` | 미구현 |
| 템플릿 작성 | [src/rag/prompts.py](src/rag/prompts.py) | `render_prompt()` | 함수 구현, 생성 호출 연결 없음 |
| 인용 검증 | [src/rag/citations.py](src/rag/citations.py) | `select_cited_evidence()` | 미구현 |
| 답변·출처 표시 | [src/ui/components.py](src/ui/components.py) | `render_response()` | 미구현 |
| 조건 탐색 | [src/services/discovery.py](src/services/discovery.py) | `discover_items()` | 미구현 |
| 특화 기능 | [src/services/domain_feature.py](src/services/domain_feature.py) | `run_domain_feature()` | 미구현 |

### 14.2 이미 준비된 코드를 활용하는 연결 순서

사전 색인이 있다는 전제에서, 사용자 질문 하나가 출처와 함께 돌아오는 경로부터 연결하면 다음 순서가 자연스럽습니다. 수집·조건 탐색·특화 기능까지의 범위는 각각 이어서 구현합니다.

1. **초기화와 의존성 전달:** 사전 색인 백엔드를 선택하고 항목·저장소·생성 클라이언트를 서비스와 노드에 전달합니다.
2. **검색:** `retrieve_evidence()`에 RAG1 ID 조회, RAG2 항목 필터 검색, 공통 자료형 변환과 번호 부여를 구현합니다.
3. **생성과 인용:** `generate()`에서 템플릿·생성 클라이언트·`select_cited_evidence()`를 연결합니다.
4. **서비스 반환:** `answer_question()`이 준비된 문서를 확인하고 그래프를 실행해 `ChatResponse`를 반환하도록 연결합니다.
5. **화면과 기록:** 항목 선택·질문 제출·진행 표시·`get_history()`·`render_response()`를 연결합니다.
6. **추가 문서 수집:** 검색어 추출·후보 선별·HTTP·원문 캐시·색인 상태를 `ensure_documents_indexed()`에서 조율합니다. 미리 색인한 PDF를 인정하는 정책도 포함합니다.
7. **다른 사용자 동작:** 조건 탐색과 도메인 특화 기능을 같은 항목 ID·근거·응답 계약으로 연결합니다.

이 문서는 함수와 설정을 정적으로 확인해 작성한 실행 설계입니다. 설명을 작성하면서 실제 앱 질의, 외부 API, 모델 다운로드, GPU 추론 또는 DB 색인은 실행하지 않았습니다. `pre.md`의 준비 단계와 이 문서의 요청 처리 단계를 연결해 검증한 뒤에 전체 실행 완료를 판단해야 합니다.
