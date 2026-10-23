# RAG_APPLICATION_PLANT

식물 100종의 기본 정보와 PDF·위키백과 문서를 검색하여 근거와 함께 답하는 RAG 애플리케이션입니다. Streamlit 화면과 FastAPI + HTML/CSS/JS 화면이 같은 서비스를 사용합니다.

2026-10-22 기준 F2001~F2016의 코드를 구현했습니다. 자동 테스트 98개와 브라우저 통합 검사 1개를 통과했고, GMS의 gpt-5-mini 호출과 위키백과 실제 수집도 확인했습니다. 작업 시각·변경 파일·역할은 [log.md](log.md), 검증 범위와 한계는 [검증 결과](docs/validation.md)에 기록했습니다.

## 현재 환경에서 실행

현재 프로젝트의 .env와 DB는 연결 검사를 마쳤습니다. 프로젝트 루트의 PowerShell에서 실행합니다.

~~~powershell
.\.venv\Scripts\python.exe -m streamlit run app.py
~~~

별도 HTML 화면을 사용하려면 다음 서버를 실행한 뒤 http://127.0.0.1:8000 을 엽니다.

~~~powershell
.\.venv\Scripts\python.exe -m uvicorn extensions.api.main:create_app --factory --host 127.0.0.1 --port 8000
~~~

두 화면 중 하나를 선택해 사용하세요. 처음 준비하는 DB라면 아래의 두 색인 명령을 먼저 실행합니다. 이미 준비된 현재 DB에는 식물 정보 100건, PDF 청크 203건과 위키백과 청크 1건이 있습니다. 이후 수집에 따라 건수는 달라집니다.

## 새 환경 설치

검증 환경은 Windows / Python 3.11입니다.

~~~powershell
py -3.11 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements-optional.txt
~~~

.env가 없다면 .env.example을 복사한 뒤 다음 항목을 설정합니다. 기존 .env를 덮어쓰지 마세요.

| 설정 | 용도 |
| --- | --- |
| gms_key | GMS 인증. OpenAI에 직접 연결할 때는 OPENAI_API_KEY 사용 |
| CHAT_MODEL | 이 프로젝트에서 선택한 채팅 모델: gpt-5-mini |
| EMBEDDING_MODEL | API 임베딩 모델. 기본 text-embedding-3-small |
| OPENAI_BASE_URL | 별도 API 주소가 필요할 때 설정. gms_key가 있으면 기본 GMS 주소 사용 |
| HTTP_USER_AGENT | 위키백과 수집용 프로젝트 이름과 공개 연락처 |

.env를 변경했다면 실행 중인 앱/서버를 재시작합니다. 운영체제 환경변수가 있으면 해당 값이 .env보다 우선합니다. 이미지 PDF의 로컬 OCR에는 Windows 한국어 OCR과 .NET 구성 요소가 필요합니다.

필수·선택 의존성 파일의 설치 계획은 pip --dry-run으로 확인했습니다. 실제 검증 환경의 일부 패키지 버전은 고정 파일과 다르며 [환경 기록](docs/validation.md)에 구분했습니다.

## 데이터 준비

~~~powershell
.\.venv\Scripts\python.exe -X utf8 -m scripts.index_items --dry-run
.\.venv\Scripts\python.exe -X utf8 -m scripts.index_documents --dry-run
.\.venv\Scripts\python.exe -X utf8 -m scripts.index_items
.\.venv\Scripts\python.exe -X utf8 -m scripts.index_documents
~~~

- RAG1: data/raw/items.json의 항목 1건을 텍스트 1개로 만들어 item_metadata에 저장합니다.
- RAG2: data/raw/documents의 PDF를 페이지별로 읽고 청킹하여 external_documents에 저장합니다.
- 현재 PDF 100건은 본문 200페이지, 청크 203개입니다. 출처 URL과 페이지 번호를 보존합니다.
- 실제 색인 명령은 임베딩 API를 호출합니다. 재실행은 같은 ID를 갱신하고 같은 문서의 오래된 청크를 정리합니다.
- 색인 성공 후 실제 출처를 data/sources.csv에 기록합니다. 이용 조건이 미확인인 자료는 확인 필요로 표시합니다.
- dry-run은 임베딩·DB 저장을 하지 않습니다. PDF 추출/OCR 캐시는 생성될 수 있습니다.

기존 BGE-M3 / E5 GPU 구현도 연결되어 있습니다. --embedding-backend bge-m3 또는 e5-base로 각각 색인하고 화면에서도 같은 백엔드를 선택하세요. 모델별 컬렉션은 분리됩니다. 이번 실제 실행 검증은 API 임베딩을 사용했습니다.

## 질문 처리 흐름

식물 선택 → 입력 검사 → 필요한 문서 수집·색인 → retrieve → generate → 인용 검사 → 답변과 실제 인용 근거 표시 순서입니다.

선택한 식물의 기본 정보를 첫 근거로 고정하고, 해당 식물의 외부 문서만 검색합니다. JSON 형식·후보 ID·인용 번호가 잘못되면 한 번 재요청하고 다시 검증합니다. 최종 검증에 실패한 답변은 보류합니다. 자료로 확인할 수 없는 내용은 확인 불가로 안내합니다.

구현 기능은 식물별 대화 기록, 조건 기반 탐색과 선택, 재배 환경에 맞춘 관리 가이드, 진행 상태, 출처·원문·PDF 페이지 표시입니다. 대화는 Streamlit 사용자 세션 또는 HTML 페이지 메모리에 저장되며, 별도 영구 대화 저장소는 없습니다.

## 검색과 수집 설정

config/settings.json과 Streamlit 사이드바에서 설정합니다.

| 설정 | 의미 |
| --- | --- |
| similarity | 질문과 유사한 외부 청크를 우선 선택 |
| mmr | 질문과의 관련성과 이미 뽑은 청크와의 중복 정도를 함께 고려 |
| top_k | 외부 근거 최대 개수. 기본 정보 1개는 별도이며 0이면 기본 정보만 검색 |
| fetch_k | MMR에서 검토할 후보 수 |
| lambda_mult | MMR의 관련성/다양성 비중. 1에 가까울수록 관련성 우선 |
| ingestion.source=local | 선택한 식물의 준비된 PDF와 JSON 문서 묶음 사용 |
| wikipedia / both / none | 위키백과 / 두 출처 / 수집 없이 기존 색인 사용 |

수집 결과는 data/processed/documents/collected_*.json에, 원문 캐시와 색인 완료 상태는 storage/cache/collection_v1에 저장합니다. 원문은 기본 7일간 재사용합니다. 색인 실패 뒤에는 저장한 원문부터 재시도하고, DB에서 사라진 청크는 복원합니다.

~~~powershell
.\.venv\Scripts\python.exe -X utf8 -m scripts.collect_documents --item-id plant-0001 --source local --dry-run
.\.venv\Scripts\python.exe -X utf8 -m scripts.collect_documents --item-id plant-0001 --source wikipedia --question "이 식물의 특징은 무엇인가요?"
~~~

위키백과 모드는 모델·네트워크 요청을 실행합니다. 식물 자체 문서가 없으면 이를 알리고 확보한 관련 문서만 사용합니다. 준비된 JSON 묶음을 사용하려면 paths.document_bundle을 설정하거나 원문 폴더에 bundle.json을 둡니다.

## 검증과 평가

~~~powershell
.\.venv\Scripts\python.exe -X utf8 -m scripts.check_runtime
.\.venv\Scripts\python.exe -X utf8 -m unittest discover -s tests/unit -v
~~~

다음 명령은 실제 외부 서비스를 호출합니다.

~~~powershell
.\.venv\Scripts\python.exe -X utf8 -m scripts.check_services --chat --wikipedia
.\.venv\Scripts\python.exe -X utf8 -m scripts.check_application
.\.venv\Scripts\python.exe -X utf8 -m scripts.evaluate_rag --item-id plant-0001
~~~

평가는 같은 질문 5개 이상의 RAG 전후 답변·근거·시간을 JSON으로 저장합니다. 사실 정확성 점수를 자동으로 만들지 않습니다. [실제 평가](docs/evaluation.md), [테스트 실행](tests/README.md), [웹 API 계약](extensions/README.md)을 참고하세요.

## 주요 파일과 데이터

| 위치 | 역할 |
| --- | --- |
| src/data, src/vectorstore | 데이터 검증, 청킹, 임베딩, 두 컬렉션 색인 |
| src/collectors, src/services/ingestion.py | 로컬/위키백과 수집, HTTP 정책, 캐시, 출처 기록 |
| src/llm.py, src/rag | 채팅 모델, 두 노드 그래프, 검색, 생성, 인용 검사 |
| src/services | 채팅·조건 탐색·관리 가이드와 공유 자원 |
| src/ui, extensions | Streamlit 및 별도 웹 화면 |
| config, prompts | 도메인·검색·수집 설정과 프롬프트 |
| storage/logs, docs | 실제 실행 결과와 검증 기록 |
| log.md | 시각별 구현 기능·변경 파일·검증 결과 |

[아키텍처](docs/architecture.md), [요구사항 대조표](docs/requirements.md), [도메인 기획](docs/domain_plan.md), [식물 데이터](docs/plant_metadata.md), [PDF 자료](docs/rag2_documents.md)에서 자세히 설명합니다.

API 키, 원본 자료, DB와 캐시는 Git 추적 대상에서 제외합니다. PDF OCR에는 오인식이 있으며 인용 번호 검사는 모든 주장에 대한 의미 검증을 대신하지 않습니다. 원문과 출처별 이용 조건을 확인한 뒤 결과·자료를 사용하세요. 공개 배포용 인증과 사용자 관리 기능은 포함하지 않은 로컬 실행 구성입니다.
