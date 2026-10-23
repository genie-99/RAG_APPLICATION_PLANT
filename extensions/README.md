# HTML 화면과 FastAPI

Streamlit과 동일한 src/services를 사용하는 별도 웹 화면입니다. 질문·인용 원문, 식물별 대화, 조건 검색·선택, 관리 가이드, 데이터 준비를 연결했습니다.

~~~powershell
.\.venv\Scripts\python.exe -m uvicorn extensions.api.main:create_app --factory --host 127.0.0.1 --port 8000
~~~

http://127.0.0.1:8000 에서 사용합니다. API 설명은 /docs에서 볼 수 있습니다. API와 정적 파일을 같은 서버에서 제공하므로 별도의 프론트엔드 빌드나 CORS 설정은 필요하지 않습니다.

| 요청 | 입력 | 응답 |
| --- | --- | --- |
| GET /health | 없음 | status |
| GET /items | 없음 | items, feature_name, disclaimer |
| POST /prepare | 없음 | indexed_items. 실제 임베딩·기본 정보 저장 |
| POST /chat | item_id, question, history | answer, cited_evidence, notices |
| POST /discover | conditions | 조건이 확인된 items |
| POST /feature | item_id, request | answer, cited_evidence, notices |

~~~json
{
  "item_id": "plant-0001",
  "question": "물을 주기 전에 무엇을 확인하나요?",
  "history": [
    {"role": "user", "content": "빛 조건은 무엇인가요?"},
    {"role": "assistant", "content": "이전 답변"}
  ]
}
~~~

history에는 선택한 식물의 user/assistant 메시지만 전달합니다. 서비스는 최근 20개 메시지를 사용합니다. 질문·조건·특화 요청은 최대 6,000자입니다. 잘못된 요청 형식은 422, 없는 항목은 404, 설정·입력 오류는 400, 외부 서비스 오류는 503으로 안내합니다.

cited_evidence에는 실제 인용한 number, title, source_type, uri, page, text만 들어갑니다. 내부 프롬프트·API 키·오류 추적은 반환하지 않습니다. 출처 URL의 인증용 쿼리를 제거하고 로컬 파일은 파일명만 표시합니다.

브라우저 대화와 가이드는 페이지 메모리에서 item_id별로 분리됩니다. 새로고침하면 초기화되며 서버는 대화 기록을 영구 저장하지 않습니다. 모델/사용자 출력은 textContent로 표시합니다.

Windows Edge의 headless 모드에서 채팅, 식물 전환, 조건 검색, 관리 가이드, 오류 후 버튼 복구, 모바일 가로 넘침을 검증했습니다. 검증은 실제 FastAPI와 테스트용 모델 응답을 연결했습니다.

- [데스크톱 캡처](../docs/screenshots/frontend_desktop.png)
- [모바일 캡처](../docs/screenshots/frontend_mobile.png)

두 캡처는 자동 검증용 식물·응답 데이터입니다. 실제 모델 연결 결과는 [검증 문서](../docs/validation.md)에 별도로 기록했습니다. 서버는 로컬 실행용이며 공개 서비스의 인증·접근 제어는 별도 구현이 필요합니다.
