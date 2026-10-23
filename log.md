# 기능 구현 작업 기록

시간대: Asia/Seoul (KST, UTC+09:00). 실제 작업 중 확인한 시각을 기록합니다.
코드 구현, 자동 테스트, 실제 외부 API 검증을 구분합니다. API 키와 사용자 대화 원문은 기록하지 않습니다.

## 2026-10-22 08:31:48 KST — 작업 시작

- 남은 기능 전체 구현 및 단계별 변경 기록 요청.
- 기존 구현: 데이터 로드, PDF/OCR·청킹, API/BGE-M3/E5 색인, 유사도/MMR 검색.
- 사용자 변경 보존: src/rag/retrieval.py의 문자열 검사 설명 주석.

## 2026-10-22 08:55:31 KST — 기준선 및 생성 기능 구현

- 변경 전 테스트 65개 통과(19.458초).
- src/llm.py 추가: GMS/OpenAI 채팅 모델 연결, JSON·텍스트 출력 검사, 오류 원문 비노출.
- src/services/runtime.py 추가: 설정·항목·모델·저장소 재사용, 질문·대화 기록 검증.
- src/rag/citations.py 수정: 실제 인용 번호 검증 및 인용된 근거만 선택.
- src/rag/nodes.py 수정: 근거 검색, 프롬프트 구성, 답변 생성, 잘못된 인용·인용 없음 처리.
- src/rag/graph.py 수정: 주입한 자원으로 검색 → 생성 두 노드 실행.
- log.md 추가: 작업 시각, 기능, 파일 역할, 검증 결과 기록.
- 새 기능 테스트는 다음 단계에서 실행 예정.

## 2026-10-22 10:04:41 KST — 수집·서비스 검증

- 새 테스트 17개 통과(1.406초). 실제 LangGraph의 검색 → 생성 경로를 테스트 모델로 실행.
- src/collectors/cache.py: 원문 캐시와 항목별 색인 상태를 분리하고 원자적으로 저장.
- src/collectors/http.py: 타임아웃, 요청 간격, 429/서버 오류 재시도, Retry-After 처리.
- src/collectors/wikipedia.py: 정확한 항목 문서 후보와 일반 후보 검색, 본문·출처 수집.
- src/services/ingestion.py: 검색어/후보 JSON 검증, 항목 자체 문서 보장, 로컬 PDF/문서 묶음 처리, 캐시·재색인 연결.
- src/services/chat.py: 입력 검증, 색인 확인, 수집 및 그래프 실행, 처리 시간 기록.
- src/services/discovery.py 및 prompts/condition_filter.txt: 후보 검색 후 실제 속성으로 모든 조건 재검증.
- src/services/domain_feature.py 및 config/domain.json: 식물 도메인과 근거 기반 관리 가이드 확정.
- tests/unit/app_fixtures.py, test_application.py: 외부 호출 없는 테스트 자원과 서비스·실패 경로 검증.
- data/sources.csv: API 키 열과 해당 값을 제거. 기존 출처 정보 보존. 저장소 과거 이력은 변경하지 않음.
- 검증 범위: 인용 오류·인용 없음, 없는 색인, 조건 미확인 항목 제외, 수집 재사용, 일부 청크 삭제 후 복구, 색인 실패 후 원문 재사용. 실제 외부 모델·위키백과 호출은 아직 미실행.

## 2026-10-22 10:34:25 KST — 환경 재확인·색인·화면/API 검증

- 사용자 지정 채팅 모델 gpt-5-mini, 제공한 공개 연락처의 HTTP_USER_AGENT를 .env에 반영. 사용자의 .env 수정 후 새 프로세스에서 다시 확인함. API 키 원문은 출력하거나 로그에 저장하지 않음.
- 실제 GMS 채팅 호출 성공: gpt-5-mini 응답 수신, 8.312초.
- 실제 위키백과 검색·본문 수집 성공: 스킨답서스 후보 4건, 본문 2,149자, 2.313초.
- 실제 API 임베딩·Chroma 저장 성공: 식물 100건 / PDF 100건·200페이지에서 청크 203건. 컬렉션 item_metadata=100, external_documents=203.
- 전체 자동 테스트 94개 통과(18.665초). 실제 임시 Chroma 테스트, API TestClient, Streamlit AppTest 포함. 테스트의 채팅·HTTP 응답은 대역을 사용하며 실제 연결 검사는 위 항목으로 구분.
- src/ui/layout.py, components.py, session.py: 항목 선택, 항목별 대화 기록, 조건 검색·선택, 관리 가이드, 진행 상태, 인용한 근거만 표시.
- extensions/api/main.py: 같은 서비스로 /items, /chat, /discover, /feature, /prepare, /health 제공. 입력 검증과 안전한 오류 응답.
- extensions/frontend/index.html, styles.css, app.js: 별도 웹 화면과 API 연결, 식물별 기록·출처 표시. 브라우저 렌더링 검증은 아직 미실행.
- src/services/errors.py: 사용자에게 보여줄 오류 문구 통합. src/source_utils.py: 인증 쿼리·로컬 상위 경로를 제외한 출처 표시.
- src/collectors/registry.py: 수집 출처 CSV 중복 방지와 인증정보 열 제외. 라이선스가 미확인인 출처는 확인 필요로 기록.
- src/collectors/local_files.py: 재사용 문서 묶음에서 같은 PDF의 다른 페이지를 허용하고 동일 페이지 중복은 거부.
- scripts/collect_documents.py: 로컬/위키백과 수집·저장·색인 CLI와 dry-run.
- scripts/evaluate_rag.py: 동일 질문 5개 이상 RAG 전후 답변·근거·시간 저장. 실제 평가 진행 중이며 사실 정확성 점수를 자동으로 만들어 넣지 않음.
- scripts/check_runtime.py: 키 설정 여부·모델명·항목/컬렉션 건수 진단. scripts/check_services.py: 선택한 외부 서비스의 실제 연결 검사.
- config/settings.json: 기본 API 임베딩, 로컬 문서 수집 연결. .env.example: 선택한 채팅 모델 기본값 명시.
- tests/unit/test_interfaces.py: API 계약·오류 비노출·출처 정리·문서 재사용·평가·실제 Streamlit 위젯 검증. 초기 화면 테스트 경로 오류를 프로젝트 절대 경로로 수정한 뒤 전체 통과.

## 2026-10-22 11:12:10 KST — 최종 수정·실제 서비스 검증·문서 정리

### 확인된 결과

- 필수 F2001~F2012 및 선택 F2013~F2016의 실행 경로를 구현하고 연결함.
- 최종 단위/서비스/API/Streamlit 검사: 98개 통과, 19.454초. 실제 임시 Chroma 검사 3개 포함.
- 최종 headless Edge 브라우저 검사: 1개 통과, 4.168초. 합계 자동 검사 99개.
- 실제 GMS 모델은 사용자가 지정한 gpt-5-mini를 유지. .env 재확인 후 채팅·위키백과 연결 성공.
- 최종 DB 확인: item_metadata 100건 / external_documents 204청크(PDF 203 + 위키백과 관련 문서 1).
- 실제 위키백과 자동 수집: 검색어 추출 → 후보 선별 → 본문 저장 → 색인 성공. 가울테리아 자체 문서 미확보는 안내함.
- 실제 온도·습도 답변 재검사: 유효한 인용 2개와 수치 반환(31.051초).
- 실제 관리 가이드 응답(29.038초), 이름 조건 탐색에서 plant-0001 반환(59.110초), 로컬 캐시 재사용 확인.
- 실제 similarity/MMR 비교: 기본 정보 1개와 외부 3개가 같은 순서로 선택됨. 이 표본에서 MMR 품질이 더 좋다고 판단하지 않음.
- 실제 5문항 RAG 전후 결과를 storage/logs/rag_evaluation_20261022.json에 저장. 초기 온도·습도 문항의 인용 실패도 삭제하지 않고 보존.
- 실제 서비스 재검사: storage/logs/application_check_20261022T015246Z.json.
- 관리 가이드의 OCR 이름 추정·추가 방제 조언을 발견해 지시문 보완. 같은 북향 창가 요청의 최종 재검사에서는 판독 불가 표시, 추가 조언 생략, 유효한 인용 2개 확인. storage/logs/guide_recheck_20261022.json에 요청과 결과 저장.
- 출처 CSV 보완: 실제 항목 100종과 PDF 100건, 위키백과 출처 기록. 기존 예시/이전 출처 행은 보존하여 파일 행 수와 실제 항목 수는 구분함.
- pip check 통과. requirements-optional.txt 설치 계획의 dry-run 통과. 실제 환경과 고정 파일의 버전 차이를 docs/validation.md에 명시.
- git diff --check 통과. 수정한 안내 문서의 예전 미구현 상태 문구를 갱신.

### 마지막 보완 파일과 역할

| 파일 | 추가·수정 기능 |
| --- | --- |
| src/llm.py | JSON/인용 등 출력 계약 위반 때 1회 재요청, 새 응답에도 같은 검증. 빈 출력도 처리 |
| src/services/ingestion.py | 검색어와 후보 ID 출력 검증에 재시도 연결, 수집 원문 내보내기·출처 기록·캐시 복구 |
| src/services/discovery.py | 조건 JSON을 재검증하고 실제 속성으로 후보 필터링 |
| src/rag/nodes.py | 잘못된/없는 인용 재생성, 최종 실패 시 보류, 정상 확인 불가 응답에는 추가 호출 없음 |
| prompts/keyword_extraction.txt | 검색어 개수·길이와 JSON 배열 형식 명확화 |
| prompts/candidate_selection.txt | 후보 없음도 candidate_ids 객체로 출력하도록 명확화 |
| prompts/answer_generation.txt | 여러 근거 번호를 각각 별도 괄호로 출력 |
| prompts/domain_feature.txt | 인용 형식, OCR 추정 금지, 원문 없는 처치·추가 조언 금지, 관리수준/요구도 구분 |
| src/collectors/registry.py | 출처 유형과 URL을 함께 사용해 중복 방지 |
| scripts/index_items.py | 기본 정보 색인 성공 후 출처 CSV 기록 |
| scripts/index_documents.py | PDF 색인 성공 후 출처 CSV 기록 |
| scripts/check_application.py | 실제 답변·관리 가이드·조건 탐색·캐시·검색 비교를 실행하고 JSON 저장 |
| tests/unit/test_application.py | 형식 오류 복구, 재시도 횟수 제한, 빈 출력, 정상 확인 불가 처리 검사 추가 |
| tests/browser/test_frontend.py | headless 브라우저에서 FastAPI/화면 연결·기록·탐색·가이드·오류·모바일 검사 |
| extensions/frontend/styles.css | 모바일 버튼에서 한글 단어 경계 줄바꿈 |
| docs/screenshots/frontend_desktop.png | 테스트용 데이터로 검증한 데스크톱 화면 |
| docs/screenshots/frontend_mobile.png | 테스트용 데이터로 검증한 모바일 화면 |
| README.md | 설치·실행·설정·수집·평가 명령과 현재 구현 상태 |
| extensions/README.md | FastAPI 실행, 입력·응답 계약, 브라우저 기록 범위 |
| tests/README.md | 자동 검사와 실제 서비스 검사의 구분, 재실행 명령 |
| docs/architecture.md | 실제 모듈 책임·두 노드 실행·출력 재검증·조건 검증 설계 |
| docs/requirements.md | 요구사항별 구현·검증 매핑과 미확인 범위 |
| docs/validation.md | 환경 버전·실제 저장/연결·테스트·문제 해결·검증 한계 |
| docs/evaluation.md | 5개 동일 질문의 전후 답변·시간·원문 대조, 실패와 후속 수정 기록 |
| docs/domain_plan.md | 식물 도메인, 100종·출처·관리 가이드·자료 선택 이유 |
| requirements.txt, requirements-optional.txt | 의존성 설치 계획 검증 여부에 맞게 설명 주석 갱신 |
| data/sources.csv | 실제 수집·색인 출처 기록 보완. API 키 열 제거 상태 유지 |
| log.md | 실제 확인 시각, 단계별 구현 파일·역할·검증 결과 통합 |

### 실행 및 남은 확인 범위

- Streamlit: .\.venv\Scripts\python.exe -m streamlit run app.py
- 별도 웹: .\.venv\Scripts\python.exe -m uvicorn extensions.api.main:create_app --factory --host 127.0.0.1 --port 8000
- 문서의 인용 번호 검사와 모든 주장에 대한 사실 검증은 구분함. OCR 오류와 모델 추론은 원문 대조 필요.
- 이번 실제 실행은 API 임베딩 사용. GPU 모델 실제 실행, 부하 검사, 다중 서버 동시 색인은 별도 검증하지 않음.
- 출처별 미확인 라이선스·재배포 조건과 기존 노출 키의 교체 여부는 완료로 표시하지 않음. Git 과거 이력은 변경하지 않음.
- 사용자의 src/rag/retrieval.py 주석과 post.md는 이 작업에서 변경하지 않음.
