# 요구사항 대조표

기준: [프로젝트 명세서](../AI코어프로젝트_2회차_요구사항정의서.pdf) 9~17쪽. 현재 상태는 **구조 준비 / 기능 미구현 / 실행 미검증**입니다. 파일 존재나 프롬프트 초안 작성만으로 기능을 완료 처리하지 않습니다.

## 필수 기능

| ID | 요구사항 | 주요 담당 파일 | 완료 판단 기준 |
| --- | --- | --- | --- |
| F2001 | 항목 메타데이터 적재 | `src/data/loader.py`, `text_builder.py` | 약 100건 이상, 항목당 필요한 속성이 포함된 1텍스트 |
| F2002 | 메타데이터 색인 | `src/vectorstore/store.py`, `indexing.py`, `scripts/index_items.py` | 항목당 1청크, 실제 건수 확인, 재실행 시 중복 없음 |
| F2003 | 검색어 추출 | `src/services/ingestion.py`, `prompts/keyword_extraction.txt` | 전문가 역할, 파싱 가능 출력, 항목 자체의 검색어 항상 포함 |
| F2004 | 외부 문서 수집·선별 | `src/collectors/`, `src/services/ingestion.py`, `prompts/candidate_selection.txt` | 후보 선별, 항목 자체 문서 우선 포함, 본문·출처, 캐시, 제공 묶음 대체 지원 |
| F2005 | 외부 문서 색인 | `src/vectorstore/chunking.py`, `indexing.py`, `scripts/index_documents.py` | 별도 컬렉션, 설정 기반 분할, 항목 간 청크 ID 충돌 없음 |
| F2006 | 근거 검색·병합 | `src/rag/retrieval.py`, `config/settings.json` | 선택 항목 메타데이터 항상 포함, 범위 제한 검색, 중복 제거, Top-k 설정 |
| F2007 | 근거 기반 생성 | `src/rag/graph.py`, `nodes.py`, `prompts/answer_generation.txt` | retrieve/generate 두 노드, 출처 유형 구분, 근거 없으면 확인 불가 |
| F2008 | 근거 표시 | `src/rag/citations.py`, `src/ui/components.py` | 주요 주장에 번호, 실제 인용한 제목·원문만 표시, 인용 없음 안내 |
| F2009 | 항목 선택·질의응답 | `src/services/chat.py`, `src/ui/layout.py`, `session.py` | 항목 선택, 항목별 대화 기록 유지 |
| F2010 | 도메인 특화 기능 | `config/domain.json`, `src/services/domain_feature.py`, `prompts/domain_feature.txt` | 도메인에 맞는 기능 1개 이상을 근거와 함께 제공 |
| F2011 | 조건 기반 항목 탐색 | `src/services/discovery.py`, `prompts/condition_filter.txt` | 자연어 조건, 후보 선별, 선택 결과에서 질문 이어가기 |
| F2012 | 진행 상태·안내 | `src/ui/components.py`, `config/domain.json` | 수집·생성 상태, 키/색인/검색 결과 안내, 해당 시 위험 도메인 안내 |

## 선택 기능

선택 여부는 아직 정하지 않았습니다. 필요한 확장 위치만 준비했습니다.

| ID | 요구사항 | 담당 위치 | 검증 기준 |
| --- | --- | --- | --- |
| F2013 | HTML/CSS/JS 프론트엔드 | `extensions/api/`, `extensions/frontend/` | 화면·서버 분리, 요청·응답 계약, 질문·답변·근거 표시 |
| F2014 | MMR 검색 | `src/rag/retrieval.py`, `config/settings.json` | 후보를 넉넉히 검색한 뒤 다양성 선별, similarity와 결과 비교 |
| F2015 | RAG 전후 품질 비교 | `scripts/evaluate_rag.py`, `docs/evaluation.md` | 5개 이상 동일 질문의 전후 답변, 사실·근거·모름 처리 비교 |
| F2016 | 여러 종류의 출처 | `src/collectors/local_files.py`, `base.py` | 2종 이상 출처, 종류 표시, 출처별 수집·분할 이유 설명 |

## 비기능 요구사항

| ID | 요구사항 | 담당 위치 | 검증 기준 |
| --- | --- | --- | --- |
| NF2001 | 응답 시간 | `src/services/chat.py`, `docs/validation.md` | 대표 질문의 전체 처리 시간 기록 및 사용성 확인 |
| NF2002 | 수집 캐시 | `src/collectors/cache.py`, `src/services/ingestion.py` | 이미 처리한 검색어의 원문 재사용, 실패 상태와 완료 상태 구분 |
| NF2003 | API 키 관리 | `.env.example`, `.gitignore`, `src/config.py` | 환경변수 관리, 소스·제출물에 키 없음 |
| NF2004 | 내부 정보 비노출 | `src/ui/components.py`, `src/collectors/http.py` | 키·전체 프롬프트·오류 추적 정보가 화면에 없음 |
| NF2005 | 모듈 분리 | `src/data/`, `collectors/`, `vectorstore/`, `rag/`, `services/`, `ui/` | 수집·색인·검색·생성·UI 분리, 도메인 속성 처리의 집중 |
| NF2006 | 외부 API 예절 | `src/collectors/http.py`, `.env.example`, `config/settings.json` | 출처별 재시도·호출 간격·식별 정보 준수 |
| NF2007 | 출처·이용 조건 | `data/sources.csv`, `docs/domain_plan.md` | 실제 사용한 데이터와 문서의 출처·이용 조건 기록 |

실행 증거와 통과 여부는 [검증 결과](validation.md)에 기록합니다. 필수 기능을 실제로 구현한 후 상태를 갱신합니다.
