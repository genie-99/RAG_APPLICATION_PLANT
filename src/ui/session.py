"""사용자 세션 안에서 식물별 대화 기록을 분리한다."""
from src.models import ChatResponse


def get_history(session, item_id: str) -> list[dict]:
    if not isinstance(item_id, str) or not item_id.strip():
        raise ValueError("대화를 저장할 식물 ID가 필요합니다.")
    histories = session.setdefault("histories", {})
    return histories.setdefault(item_id, [])


def append_turn(session, item_id: str, question: str, response: ChatResponse) -> None:
    history = get_history(session, item_id)
    history.extend([
        {"role": "user", "content": question},
        {"role": "assistant", "content": response.answer, "response": response},
    ])


def select_item(session, item_id: str) -> None:
    session["selected_item_id"] = item_id


def clear_history(session, item_id: str) -> None:
    session.setdefault("histories", {})[item_id] = []
