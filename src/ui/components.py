"""F2008/F2012: 근거 카드, 단계별 진행 상태, 안내 메시지의 공통 표시.

근거 카드에는 실제 인용된 제목과 URL 또는 파일명·쪽 번호, 출처 종류를 표시한다.
키 누락, 색인 없음, 검색 결과 없음, 인용 없음, 호출 실패를 사용자에게 안내한다.
위험 도메인은 설정된 안내를 표시한다. API 키·전체 프롬프트·추적 정보는 노출하지 않는다.
"""

from src.models import ChatResponse


def render_response(response: ChatResponse) -> None:
    raise NotImplementedError("F2008/F2012: 답변·근거·상태 안내 표시를 구현하세요.")
