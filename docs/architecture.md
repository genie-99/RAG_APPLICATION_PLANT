# 파일 아키텍처와 RAG 파이프라인 설계

기준: [프로젝트 명세서](../AI코어프로젝트_2회차_요구사항정의서.pdf) 5~8쪽의 책임 분리와 기획 항목, 11~17쪽의 구현 명세. 2026-10-22 구현과 실행 결과를 반영했습니다. 검증 범위는 [검증 기록](validation.md)에서 구분합니다.

## 책임과 의존 방향

```text
app.py → src/ui → src/services
                    ├─ src/data           항목 로드·텍스트 구성
                    ├─ src/collectors     원문 수집·캐시·호출 정책
                    ├─ src/vectorstore    청킹·임베딩·색인
                    └─ src/rag            검색·생성·인용
                          └─ src/vectorstore

공통 계약: src/models.py    공통 설정: src/config.py
```

UI는 서비스 함수를 호출하고, 서비스가 수집·색인·RAG 실행을 조율합니다. 수집기와 검색 모듈은 Streamlit을 import하지 않습니다. 도메인별 속성 해석은 `src/data/`, 역할·특화 지시문은 `config/domain.json`에 모읍니다. 선택형 API도 동일한 서비스를 사용합니다.

| 파일 | 책임 |
| --- | --- |
| `src/config.py` | 루트 기준 경로, JSON 설정, 환경변수 로딩 |
| `src/llm.py` | 채팅 모델 연결, 텍스트/JSON 검증, 출력 형식 오류 1회 재시도 |
| `src/services/runtime.py` | 설정·항목·모델·저장소 재사용, 입력 검사, 공유 자원 잠금 |
| `src/services/errors.py` | 외부 오류 원문을 노출하지 않는 사용자 안내 |
| `src/source_utils.py`, `src/collectors/registry.py` | 안전한 출처 주소 표시와 출처 CSV 기록 |
| `src/models.py` | DomainItem, SourceRef, DocumentCandidate, SourceDocument, Chunk, Evidence, ChatResponse |
| `src/data/loader.py` | 약 100건 이상의 항목 로드, 필수 필드와 고유 ID 검증 |
| `src/data/text_builder.py` | 도메인 속성을 합친 항목당 하나의 색인 텍스트 |
| `src/collectors/base.py` | 출처별 후보 검색과 본문 수집의 공통 계약 |
| `src/collectors/wikipedia.py` | 기본 출처 후보인 한국어 위키백과 어댑터 |
| `src/collectors/local_files.py` | 제공 문서 묶음 대체 수집, 선택 과제의 PDF 로딩 |
| `src/collectors/cache.py` | 원문 재사용과 수집·색인 완료 상태 관리 |
| `src/collectors/http.py` | 타임아웃, 재시도, 호출 간격, 출처 식별 정보 |
| `src/vectorstore/store.py` | 임베딩 클라이언트와 Chroma 컬렉션 연결 |
| `src/vectorstore/chunking.py` | 설정 기반 외부 문서 분할, 출처·쪽 번호 보존 |
| `src/vectorstore/indexing.py` | 결정적 ID로 중복 없는 색인과 실제 저장 건수 반환 |
| `src/rag/state.py` | 항목, 질문, 대화 기록, 근거, 답변의 공유 상태 |
| `src/rag/graph.py` | retrieve와 generate의 두 노드 연결 |
| `src/rag/nodes.py` | 검색 및 생성 노드의 구현 위치 |
| `src/rag/retrieval.py` | 항목 고정 근거, 외부 검색, 필터링, 병합·중복 제거 |
| `src/rag/citations.py` | 답변의 인용 번호 검증, 사용한 근거만 선별 |
| `src/rag/prompts.py` | 외부 프롬프트 템플릿 로드 |
| `src/services/ingestion.py` | 검색어 추출·후보 선별·수집·색인 흐름 조율 |
| `src/services/chat.py` | 준비 상태 확인 → 수집 준비 → 그래프 실행 |
| `src/services/discovery.py` | 자연어 조건 검색 후 조건 충족 항목 선별 |
| `src/services/domain_feature.py` | 선택 도메인의 특화 기능과 공통 근거 처리 연결 |
| `src/ui/layout.py` | 항목 선택, 채팅, 조건 탐색, 특화 기능의 화면 배치 |
| `src/ui/session.py` | 사용자 세션 안의 항목별 대화 기록 |
| `src/ui/components.py` | 답변·근거 카드·진행 상태·사용자 안내 |

위 책임의 코드는 Streamlit과 FastAPI에서 연결해 실행합니다. 기본 임베딩은 API이며 기존 BGE-M3/E5 구현을 선택할 수도 있습니다. 이번 실제 연결 검증은 API 임베딩과 gpt-5-mini를 사용했습니다.

## 데이터 준비와 수집 흐름

1. `data/raw/items.json`을 읽어 고유한 `item_id`와 출처를 검증합니다. 예시 JSON 1건은 실제 데이터 충족 근거가 아닙니다.
2. 도메인 설정의 속성을 포함해 항목 1건당 1텍스트를 생성하고 `item_metadata`에 색인합니다.
3. 질문과 항목을 프롬프트 1에 전달해 검색어 JSON 배열을 받습니다. 결과를 검증하고 항목의 정확한 이름을 코드에서도 반드시 포함합니다.
4. 수집 캐시를 확인한 뒤 필요한 검색만 수행하고 제목·요약·출처를 후보로 모읍니다.
5. 프롬프트 2로 후보 ID를 선별합니다. 선택 항목 자체 문서는 선별 결과와 최소 길이 규칙보다 우선하여 반드시 포함합니다. 원문을 찾지 못하면 이를 안내하고 수집 완료로 가장하지 않습니다.
6. 선별된 본문과 원문 출처를 저장합니다. 외부 호출이 제한되면 제공 문서 묶음을 같은 데이터 계약으로 읽습니다.
7. 청킹 후 `external_documents`에 색인합니다. 성공한 뒤에만 해당 항목의 색인 완료 상태를 기록합니다.

수집과 색인은 `ingestion.py`가 조율하며 LangGraph 실행 전에 준비합니다. 이렇게 하면 명세서의 검색·생성 두 노드 구성을 유지할 수 있습니다.

## 두 컬렉션과 식별자

| 구분 | `item_metadata` | `external_documents` |
| --- | --- | --- |
| 단위 | 항목당 1청크 | 외부 문서의 분할 청크 |
| ID | `item_id` | `item_id:document_id:chunk_index` (쪽 번호가 있으면 `document_id` 뒤에 `page-N` 추가) |
| 본문 | 항목명·요약·도메인 속성 | 원문 일부 |
| 필수 메타데이터 | item_id, title, source_type, source_uri | item_id, document_id, chunk_index, title, source_type, source_uri, query, collected_at |
| 추가 필드 | 조건 탐색에 필요한 스칼라 속성 | PDF의 page, 원문 식별 정보 |
| 검색 역할 | 선택 항목의 고정 근거와 조건 탐색 | 질문 유사도에 따른 외부 근거 |

`SourceRef`는 코드의 중첩 구조입니다. Chroma 저장 시 `source_type`, `source_uri`, `source_title`, `page` 등의 필드로 평탄화하고 값이 없는 필드는 생략합니다. RAG1의 `title`은 식물명, RAG2의 `title`은 출처 제목입니다. 목록·딕셔너리 속성은 검색용 텍스트에 포함하고 문자열·숫자·참거짓 속성은 필터용 메타데이터에도 저장합니다. `None`을 독성 없음 같은 값으로 추정하지 않습니다. 갱신 시 사라진 메타데이터 키도 제거하여 이전 속성값이 검색에 남지 않도록 합니다.

`document_id`는 출처 종류와 정규화한 원문 URL/파일 식별자를 사용해 결정적으로 생성합니다. 예를 들어 SHA-256 값을 사용할 수 있습니다. 청킹은 설정된 글자 수와 겹침 길이를 사용하며 본문의 공백과 줄바꿈을 유지합니다. PDF는 페이지별 `SourceDocument`로 전달하고, 청크 ID에 `page-N`을 추가해 페이지 간 충돌을 방지합니다. `chunk_index`는 각 문서 또는 페이지 안에서 0부터 부여합니다. 청크 ID를 구성할 때 항목 ID와 문서 ID는 각각 URL 인코딩하므로 구분자가 포함되어도 충돌하지 않습니다. 서로 다른 항목이 같은 문서를 사용해도 청크 ID는 달라야 합니다.

동일 항목 또는 문서를 다시 색인하면 upsert합니다. 청킹 설정 변경으로 청크 수가 줄어든 경우 같은 `item_id`와 `document_id`에 속한 오래된 청크도 제거합니다. 다른 항목의 청크를 삭제하면 안 됩니다. 임베딩 모델을 바꾸면 해당 컬렉션을 재구축하고 질의 임베딩도 같은 모델을 사용합니다.

`index_items()`는 내부에서 `build_item_text()`를 호출하고 `create_stores()`의 첫 번째 저장소에 저장합니다. `index_document_chunks()`는 두 번째 저장소를 받으며, **같은 항목/문서의 최신 청크 전체를 한 번에 전달**해야 합니다. PDF도 모든 페이지의 청크를 모아 호출합니다. 입력에 포함되지 않은 문서는 유지하고, 빈 목록은 삭제 범위를 알 수 없으므로 기존 데이터를 유지하며 0을 반환합니다.

색인은 64건씩 저장하고 ID·본문·메타데이터를 다시 조회해 확인합니다. 새 청크 전체의 저장 확인이 끝난 뒤에만 해당 문서의 오래된 청크를 삭제합니다. 반환값은 이번 입력의 저장 확인 건수이며, 신규 추가 건수나 컬렉션 전체 건수가 아닙니다. 여러 배치가 하나의 트랜잭션은 아니므로 실패하면 일부 갱신이 남을 수 있고, 같은 전체 입력으로 재시도해야 합니다. 같은 문서를 동시에 색인하는 실행은 지원하지 않습니다.

## 수집 캐시

- 검색 결과와 원문은 출처 종류·정규화한 검색어 또는 원문 식별자로 재사용합니다. 다른 항목에서 같은 원문을 쓰면 다시 다운로드하지 않고 항목 연관관계를 새로 부여합니다.
- 항목별 색인 완료 키는 `item_id + 출처 종류 + 정규화한 검색어`를 기준으로 관리합니다. 원문 저장 완료와 색인 완료는 서로 다른 상태입니다.
- 색인 상태에는 청킹 설정·임베딩 모델·컬렉션 세대를 포함한 지문을 저장합니다. 설정 변경이나 DB 재생성 시 캐시된 원문을 재색인합니다.
- 실패한 호출이나 색인을 완료로 기록하지 않습니다. 같은 질문을 반복한 경우 외부 호출이 생략되는지 검증합니다.

## 검색과 생성

```text
질문 → chat 서비스 → 필요한 수집·색인 준비
     → START → retrieve → generate → END
     → 답변 + 실제 인용된 근거 → 화면
```

`graph.py`는 `StateGraph`에 두 노드와 시작·종료 연결을 등록하고, 주입한 Runtime을 사용해 실행합니다. 상태·노드·간선 구성은 [LangGraph Graph API 문서](https://docs.langchain.com/oss/python/langgraph/graph-api)를 참고했습니다.

`retrieve`는 선택 항목의 메타데이터를 ID로 조회해 항상 포함합니다. 해당 메타데이터가 없다면 색인 필요 안내를 제공합니다. 외부 문서는 `item_id`로 검색 범위를 제한합니다. 병합할 때 메타데이터를 우선 보존하고 동일 청크 ID 및 정규화한 본문이 같은 외부 청크를 제거한 뒤 1부터 번호를 부여합니다.

`generate`는 번호·출처 유형·제목·출처·본문을 포함한 근거를 프롬프트로 제공합니다. 근거가 질문을 뒷받침하지 못하면 확인 불가로 답하도록 지시합니다. 대화 기록은 질문 맥락에만 사용합니다. 생성 후 `[근거 N]`을 검증하여 실제 존재하는 번호만 허용하고, 실제 인용된 문서만 화면에 전달합니다. 형식이 잘못되면 1회 재생성하고 같은 검증을 다시 적용합니다. 최종 실패는 답변 보류로 처리합니다. 인용 번호 검사는 주장 전체의 사실성을 자동으로 증명하는 검사가 아닙니다.

## 프롬프트 계약

`src/rag/prompts.py`는 `string.Template`의 `$변수`를 치환합니다. JSON 예시의 중괄호는 그대로 유지됩니다.

| 파일 | 역할 | 입력 변수 | 출력 |
| --- | --- | --- | --- |
| `keyword_extraction.txt` | 필수 프롬프트 1 | expert_role, item, question | 문자열 JSON 배열 |
| `candidate_selection.txt` | 필수 프롬프트 2 | expert_role, item, question, candidates | candidate_ids 배열을 담은 JSON 객체 |
| `answer_generation.txt` | 필수 프롬프트 3 | expert_role, item, question, history, evidence | `[근거 N]`이 포함된 답변 |
| `condition_filter.txt` | F2011 후보 조건 확인 | expert_role, conditions, candidates | item_ids와 검증할 constraints를 담은 JSON 객체 |
| `domain_feature.txt` | F2010 특화 기능 | expert_role, feature_instruction, request, item, evidence | 근거를 포함한 기능 응답 |

JSON 형식과 ID의 후보 목록 포함 여부는 코드로 검증합니다. 조건은 실제 속성에 eq/contains/gte/lte로 다시 적용합니다. 알 수 없는 값은 조건 충족으로 간주하지 않습니다. 프롬프트만으로 필수 포함·출처 검증·조건 충족을 보장하지 않습니다.

## 설정과 변경 이유

| 설정 | 초기값 | 의미와 선정 이유 |
| --- | --- | --- |
| chunk_size | 1000자 | 명세서 예시를 출발점으로 사용 |
| chunk_overlap | 200자 | 명세서 예시, 경계 문맥 보존 목적 |
| top_k | 5 | 외부 근거 수의 상한. 초기 제안값이며 실험 후 조정 |
| 전체 근거 상한 | 1 + top_k | 선택 항목 메타데이터 1개를 별도로 보장 |
| search_type | similarity | 필수 유사도 검색, MMR 선택 시 변경 |
| fetch_k / lambda_mult | 30 / 0.5 | MMR 선택 시 비교를 시작할 제안값 |
| HTTP timeout / max_retries / interval | 15초 / 3회 / 1초 | 초기 제안값. 실제 출처 정책이 우선 |

실험 전에는 최적값으로 간주하지 않습니다. 변경한 청크 수·근거 목록·응답 시간은 `validation.md`에 기록합니다.

## 화면·운영 경계

Streamlit 화면은 `src/ui/`에 배치합니다. 시작 화면의 텍스트 표시는 [Streamlit 문서](https://docs.streamlit.io/develop/api-reference/write-magic/st.write)를 참고했습니다. 항목 선택과 대화 기록은 사용자 세션 안에서 `item_id`별로 구분하고, 조건 탐색 결과도 같은 `item_id`로 연결합니다.

문서 수집·답변 생성 단계는 진행 상태를 표시합니다. API 키 누락, 색인 없음, 검색 결과 없음, 호출 실패와 인용 없음은 별도 메시지로 처리합니다. 도메인 확정 시 위험 여부와 안내 문구를 지정합니다. 화면에는 키·전체 프롬프트·오류 추적 정보를 표시하지 않습니다. 운영 로그에서도 민감정보를 제거합니다.

API 키는 환경변수, 데이터와 문서는 `data/`, DB와 캐시는 `storage/`, 출처·이용 조건은 `data/sources.csv`, 검증 자료는 `docs/`에서 관리합니다. 선택형 프론트엔드에서도 이 경계를 유지합니다.
