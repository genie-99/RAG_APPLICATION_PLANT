"""NF2006: 타임아웃, 제한된 재시도, backoff, 호출 간격, User-Agent 책임.

429/일시적 서버 오류 재시도와 Retry-After를 처리한다. 인증/잘못된 요청은
무조건 재시도하지 않는다. API 키·본문 전체가 오류 로그에 포함되지 않도록 한다.
"""


def create_http_client(settings: dict, user_agent: str) -> object:
    raise NotImplementedError("NF2006: 출처별 호출 정책을 적용한 HTTP 클라이언트를 구현하세요.")
