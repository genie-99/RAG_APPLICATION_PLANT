# RAG_APPLICATION_PLANT

`AI코어프로젝트_2회차_요구사항정의서.pdf`를 바탕으로 만든 프로젝트입니다. Python 3.10+, Streamlit, ChromaDB, LangGraph를 기준으로 구성했습니다. 현재 준비한 데이터는 식물 메타데이터와 PDF이며, 도메인 설정은 `config/domain.json`에서 관리합니다.

항목 로드·텍스트 생성, PDF 본문 추출/OCR·청킹, Chroma 연결·색인과 두 색인 실행 명령을 구현했습니다. 현재 환경에는 Chroma/LangChain 패키지가 없어 실제 DB/API 연동은 아직 검증하지 못했습니다. 검색어 기반 자동 수집, 검색·답변 생성과 서비스 화면 연결은 남아 있으며, UI는 시작 안내를 표시합니다. 단계별 파일 흐름은 [pre.md](pre.md)에 정리했습니다.

## 파일 구조

```text
RAG_AI모델/
├── AI코어프로젝트_2회차_요구사항정의서.pdf  # 원본 명세
├── app.py                                # Streamlit 실행 진입점
├── requirements.txt                      # 명세서의 필수 라이브러리 버전
├── requirements-optional.txt             # 선택 기능: 웹 API / PDF
├── .env.example                          # API 키, 모델명, User-Agent 예시
├── config/
│   ├── settings.json                     # 경로, 컬렉션, 청킹, 검색, HTTP 설정
│   └── domain.json                       # 도메인 속성, 역할, 특화 기능, 안내
├── src/
│   ├── config.py                         # 프로젝트 기준 경로와 설정 읽기
│   ├── models.py                         # 항목 / 문서 / 청크 / 근거 데이터 계약
│   ├── data/                             # 항목 로드와 도메인별 색인 텍스트
│   ├── collectors/                       # 외부 검색·본문 수집·캐시·HTTP 정책
│   ├── vectorstore/                      # Chroma 연결, 임베딩, 청킹, 색인
│   ├── rag/                              # retrieve → generate, 근거 번호 처리
│   ├── services/                         # 수집 조율, 채팅, 조건 탐색, 특화 기능
│   └── ui/                               # Streamlit 화면, 대화 상태, 공통 표시
├── prompts/                              # 필수 프롬프트 3개 + 서비스용 초안
├── scripts/                              # 메타데이터 색인, 문서 수집·색인, 평가
├── data/
│   ├── raw/items.example.json            # 입력 형식 예시, 실제 항목 데이터 아님
│   ├── raw/documents/                    # PDF / 제공 문서 묶음 등 원본
│   ├── processed/documents/              # 출처를 보존한 수집 결과
│   └── sources.csv                       # 출처와 이용 조건 기록
├── storage/
│   ├── chroma/                           # 영속 Vector DB
│   ├── cache/                            # 수집·색인 완료 캐시
│   └── logs/                             # 민감정보를 제거한 운영 로그
├── extensions/
│   ├── api/                              # F2013 선택 시 FastAPI 어댑터
│   └── frontend/                         # F2013 선택 시 HTML/CSS/JS
├── tests/                                # 구현 후 검증할 시나리오
└── docs/
    ├── architecture.md                   # 파일별 책임과 RAG 파이프라인 설계
    ├── requirements.md                   # F2001~F2016 / NF2001~NF2007 매핑
    ├── domain_plan.md                    # 도메인 확정과 출처·특화 기능 기획
    ├── validation.md                     # 테스트 결과, 셀프·상호 점검 양식
    ├── evaluation.md                     # 선택 과제: RAG 전후 비교 양식
    └── screenshots/                      # 검증 화면 캡처
```

파일별 책임과 컬렉션 설계는 [아키텍처 문서](docs/architecture.md), 요구사항별 구현 위치는 [요구사항 대조표](docs/requirements.md)를 확인하세요.

## 개발 환경과 시작 화면

Python 3.10 이상을 설치한 뒤 프로젝트 루트의 PowerShell에서 실행합니다.

```powershell
py -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
Copy-Item .env.example .env
.\.venv\Scripts\python.exe -m streamlit run app.py
```

`.env`가 이미 있으면 복사 단계를 건너뜁니다. 라이브러리 버전은 PDF 5~6쪽을 그대로 옮겼으며 전체 의존성 설치와 앱 실행은 검증하지 못했습니다. 프로젝트의 `.venv/Scripts/python.exe`로 입력 준비 명령과 단위 테스트는 실행할 수 있습니다.

`.env`의 모델명과 API 키는 실제 사용하는 서비스에 맞게 입력합니다. 외부 수집기를 구현할 때는 `HTTP_USER_AGENT`에 해당 출처가 요구하는 식별 정보를 설정합니다. 환경변수 연결 책임은 `src/config.py`에 있습니다.

## 구현 순서

1. `docs/domain_plan.md`와 `config/domain.json`에 도메인, 100건 이상의 항목, 출처·이용 조건, 근거가 필요한 질문 3개 이상을 정리합니다. 도메인 특화 기능도 이 단계에서 정합니다.
2. `data/raw/items.json`을 준비하고 `src/data/` 및 `src/vectorstore/`를 구현합니다. 항목 1건을 1청크로 색인하고 재실행 시 중복이 없는지 확인합니다.
3. 검색어 추출 → 캐시 확인 → 문서 후보 검색·선별 → 본문 수집 → 청킹·색인 순서로 `src/services/ingestion.py`와 수집기를 구현합니다.
4. `src/rag/`에서 선택 항목 메타데이터를 항상 포함하고, 해당 항목의 외부 근거를 검색·병합해 답변을 생성합니다. 본문에서 실제 인용한 근거만 표시합니다.
5. `src/services/`와 `src/ui/`를 연결하여 항목별 채팅, 조건 탐색, 도메인 특화 기능, 진행 상태와 오류 안내를 구현합니다.
6. `docs/validation.md`에 실행 결과를 기록하고 선택한 심화 기능을 추가합니다.

## RAG1·RAG2 데이터 준비 명령

프로젝트 루트에서 먼저 입력을 확인합니다. `--dry-run`은 임베딩 API와 Chroma를 사용하지 않습니다. RAG2의 PDF 추출/OCR 캐시는 생성·갱신될 수 있습니다.

```powershell
.\.venv\Scripts\python.exe -X utf8 -m scripts.index_items --dry-run
.\.venv\Scripts\python.exe -X utf8 -m scripts.index_documents --dry-run
```

- RAG1: `config/settings.json`의 `paths.items`에서 식물 정보를 읽고 `config/domain.json`의 최소 항목 수와 텍스트 필드를 적용합니다.
- RAG2: `paths.raw_documents`의 PDF를 읽고 현재 청킹 설정으로 모든 페이지를 나눕니다. 식물 ID와 출처는 다운로드 기록 또는 파일명에서 가져옵니다. `plants.json`이나 `pdf_chunks.json`은 필요하지 않습니다.

현재 데이터의 입력 준비 결과는 식물 텍스트 100개, PDF 100건·본문 페이지 200개·청크 203개입니다. 이 수는 입력과 청킹 설정에 따라 바뀝니다.

실제 저장에 필요한 라이브러리를 설치하고 `.env`의 인증정보와 임베딩 모델을 설정한 뒤, `--dry-run` 없이 실행합니다. 기존 `gms_key`를 사용할 수 있으며 연결 방식은 `src/vectorstore/store.py`에 설명되어 있습니다.

```powershell
.\.venv\Scripts\python.exe -m pip install chromadb==1.5.9 langchain-chroma==1.1.0 langchain-openai==1.4.3
.\.venv\Scripts\python.exe -X utf8 -m scripts.index_items
.\.venv\Scripts\python.exe -X utf8 -m scripts.index_documents
```

각 명령은 입력 건수, 이번 입력의 저장 확인 건수, 색인 전후 컬렉션 전체 건수를 출력합니다. 기본 설정에서는 `storage/chroma/`의 `item_metadata`와 `external_documents` 컬렉션에 각각 저장됩니다. 실패하면 0이 아닌 종료 코드로 끝나며 색인 완료 메시지를 출력하지 않습니다.

재실행하면 임베딩을 다시 요청하고 같은 ID를 갱신합니다. RAG2는 이번에 처리한 같은 식물/문서의 오래된 청크를 정리합니다. 입력에서 빠진 식물이나 PDF 전체를 자동 삭제하지는 않습니다. 검색어 기반 문서 자동 수집 명령인 `scripts.collect_documents`와 수집 완료 캐시는 아직 구현되지 않았습니다.

## 필수 기능과 선택 기능

- 필수 F2001~F2012: 항목 준비, 두 컬렉션 색인, 검색어 추출·후보 선별·근거 답변, 항목별 대화, 조건 탐색, 도메인 특화 기능, 상태 안내.
- 선택 F2013: `extensions/`의 화면·API 분리. API에서도 같은 `src/services/`를 사용합니다.
- 선택 F2014: `config/settings.json`의 `search_type`, `fetch_k`, `lambda_mult`로 MMR 확장.
- 선택 F2015: `scripts/evaluate_rag.py`와 `docs/evaluation.md`로 5개 이상 질문의 전후 비교.
- 선택 F2016: `src/collectors/local_files.py`에 PDF 등 추가 출처 연결.

필수·선택 기능 모두 구현 상태는 [요구사항 대조표](docs/requirements.md)에 기록합니다. 구조가 준비되었다는 사실은 기능 완료를 의미하지 않습니다.

## 데이터와 제출물

사용 데이터의 출처·라이선스·이용 조건은 `data/sources.csv`에 기록합니다. 현재 준비된 식물 데이터와 PDF의 설명은 `docs/plant_metadata.md`와 `docs/rag2_documents.md`를 참고합니다. 원본 데이터, Vector DB, 캐시와 API 키는 기본적으로 Git 추적에서 제외합니다. 제출 시 데이터의 재준비 방법 또는 이용 조건상 배포 가능한 데이터 묶음을 함께 준비합니다.

제출 문서는 `docs/`에 작성하며 요구사항 정의서, RAG 파이프라인 설계, 검증 결과와 캡처, 셀프·상호 체크리스트를 포함합니다. 제출 파일명은 명세서에 따라 `AI 코어프로젝트 2_[주제명]_지역_반_성명.zip`으로 정합니다.
