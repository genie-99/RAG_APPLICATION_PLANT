"""F2009: st.session_state 내 item_id별 대화 기록과 선택 항목 관리.

사용자별 세션의 histories[item_id]를 사용한다. 대화를 전역 변수나 공유 자원 캐시에
저장하지 않는다. 조건 탐색 결과 선택 시 selected_item_id만 바꾸고 항목별 기록을 유지한다.
"""


def get_history(session: object, item_id: str) -> list[dict[str, str]]:
    raise NotImplementedError("F2009: 사용자 세션의 항목별 대화 기록을 구현하세요.")
