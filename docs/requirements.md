# 요구사항 대조표

기준: 프로젝트 명세의 F2001~F2016 / NF2001~NF2007. 2026-10-22 기준 필수·선택 기능 코드를 모두 연결했습니다. 자동 검증은 98개와 브라우저 검사 1개를 통과했습니다. 실제 API 실행, 테스트 대역, 아직 수동 확인이 필요한 항목을 아래처럼 구분합니다.

## 필수 기능

| ID | 구현 기능 | 주요 파일 | 검증 |
| --- | --- | --- | --- |
| F2001 | 100종 로드, 속성을 합친 항목별 텍스트 | src/data/loader.py, text_builder.py | 실제 입력 100건 |
| F2002 | 기본 정보 임베딩·영속 색인 | src/vectorstore/store.py, indexing.py, scripts/index_items.py | 실제 저장 100건, 임시 Chroma에서 재색인·중복 방지 |
| F2003 | 질문 기반 검색어와 정확한 항목 이름 보장 | src/services/ingestion.py, prompts/keyword_extraction.txt | 실제 모델 JSON, 이름 누락·잘못된 형식 테스트 |
| F2004 | 후보 선별, 자체 문서 우선, 본문·출처·원문 캐시 | src/collectors, src/services/ingestion.py | 실제 위키백과 검색·수집·색인, 자체 문서 없음 안내, 실패 후 재사용 |
| F2005 | 별도 문서 컬렉션, PDF 페이지별 청킹 | src/vectorstore, scripts/index_documents.py | 실제 PDF 100건·200페이지·203청크, 오래된 청크 정리 테스트 |
| F2006 | 기본 정보 고정, 해당 항목만 검색, 중복 제거 | src/rag/retrieval.py | 실제 similarity/MMR, top_k·필터·빈 검색·실패 경로 테스트 |
| F2007 | retrieve → generate, 근거 기반 답변, 확인 불가 처리 | src/rag/graph.py, nodes.py, src/llm.py | 실제 5문항 비교와 온도·습도 재검증 |
| F2008 | 유효한 인용 번호 검사, 인용 원문·출처만 표시 | src/rag/citations.py, src/ui/components.py | 잘못된 번호 거부, 1회 재생성, Streamlit/브라우저 근거 표시 |
| F2009 | 항목 선택·질문, 사용자/항목별 대화 | src/services/chat.py, src/ui/session.py, layout.py | 식물 전환·복원·선택 항목 기록 지우기 |
| F2010 | 재배 환경에 맞춘 관리 체크리스트 | src/services/domain_feature.py, config/domain.json | 실제 모델 응답과 출처, OCR 추정 억제 지시 추가 |
| F2011 | 자연어 조건 후보 검색·실제 속성 검증·선택 | src/services/discovery.py, prompts/condition_filter.txt | 실제 이름 조건 검색, 알 수 없는 속성 제외, 결과에서 채팅 이동 |
| F2012 | 수집·생성 단계, 설정/색인/모델 오류 안내 | src/services/errors.py, src/ui | API 오류 비노출, 진행 상태, 독성 정보 미확인 안내 |

## 선택 기능

| ID | 구현 기능 | 주요 파일 | 검증 |
| --- | --- | --- | --- |
| F2013 | HTML/CSS/JS와 FastAPI 연결 | extensions/api, extensions/frontend | 실제 headless Edge의 채팅·탐색·가이드·모바일 배치 |
| F2014 | MMR 검색 설정 | src/rag/retrieval.py | 실제 유사도/MMR 결과 비교, 항목 필터 보존. 이 표본은 결과가 같음 |
| F2015 | 동일 질문 5개 이상 RAG 전후 답변·근거·시간 저장 | scripts/evaluate_rag.py | 실제 5문항 실행, 원본 JSON 보존. 종합 정확도 점수는 산출하지 않음 |
| F2016 | 메타데이터·PDF·위키백과·제공 JSON 묶음 | src/collectors | PDF/위키백과 실제 수집과 출처 표시, 다중 페이지 묶음 재사용 테스트 |

## 비기능 요구사항

| ID | 구현·관찰 | 남은 확인 범위 |
| --- | --- | --- |
| NF2001 | 답변·가이드·탐색 시간 기록, 진행 상태 표시 | 표본 답변 31.051초, 가이드 29.038초, 탐색 59.110초. 부하 성능·최적화는 검증하지 않음 |
| NF2002 | 원문 캐시와 색인 완료 분리, 지문 변경/누락 청크 복구 | 테스트와 실제 로컬 캐시 재사용 확인 |
| NF2003 | .env 인증정보, 소스 CSV의 API 키 열 제거 | 기존에 저장된 키의 과거 Git 이력은 삭제하지 않음. 키 교체 여부는 미확인 |
| NF2004 | 안전한 오류 문구, 입력 오류 원문·프롬프트 비노출 | 테스트에서 오류 비밀 문자열과 추적 정보가 화면/API에 없음을 확인 |
| NF2005 | 데이터·수집·색인·검색·생성·서비스·UI 분리 | 공통 Runtime과 출처 정리 모듈 사용 |
| NF2006 | User-Agent, 요청 간격, 타임아웃, Retry-After 재시도 | 실제 위키백과 연결 및 429/401 테스트 |
| NF2007 | 실제 항목/PDF/위키백과 출처를 CSV에 기록 | 출처별 라이선스·재배포 조건은 미확인 항목이 남음. 사용 승인으로 표시하지 않음 |

인용 번호의 유효성과 주장 전체의 사실성은 별개입니다. OCR 오인식과 모델의 추가 추론은 원문 대조가 필요합니다. 상세 실행 증거는 [검증 결과](validation.md), 실제 비교 내용은 [평가 기록](evaluation.md)에 있습니다.
