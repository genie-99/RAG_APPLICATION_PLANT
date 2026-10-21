# 선택 기능 확장 위치

F2013을 선택할 때 `api/main.py`에 FastAPI 어댑터를, `frontend/`에 HTML·CSS·JavaScript 화면을 구현합니다. 필수 기능은 Streamlit으로 개발합니다. 이 디렉터리는 기능 구현 전의 자리표시자입니다.

API는 `src/services/`를 호출합니다. 수집·검색·생성 로직을 다시 작성하지 않습니다. 필요한 패키지는 루트의 `requirements-optional.txt`에 정리했습니다.

요청·응답 계약 초안:

| 요청 | 입력 | 응답 |
| --- | --- | --- |
| `GET /items` | 없음 | `items`: item_id, title 목록 |
| `POST /chat` | item_id, question, 해당 항목의 history | answer, cited_evidence, notices |
| `POST /discover` | conditions | 조건을 만족하는 items |
| `POST /feature` | item_id, request | answer, cited_evidence, notices |

`cited_evidence`에는 실제 사용한 number, title, source_type, uri, page만 전달합니다. 내부 프롬프트와 API 키, 오류 추적 정보는 포함하지 않습니다. 사용자별·항목별 기록은 분리합니다. API가 기록을 저장하도록 확장한다면 사용자/세션 식별자를 계약에 추가합니다.

F2014는 `src/rag/retrieval.py`, F2015는 `scripts/evaluate_rag.py`, F2016은 `src/collectors/`에 확장합니다. PDF 쪽 번호와 원래 출처 유형을 유지합니다.
