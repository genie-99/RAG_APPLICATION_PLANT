"""화면, API, 출처 목록에서 공통으로 사용하는 출처 주소 정리."""
from pathlib import PurePosixPath
from urllib.parse import parse_qsl, unquote, urlencode, urlsplit, urlunsplit


def source_location(uri: str) -> str:
    parsed = urlsplit(uri)
    if (parsed.scheme in ("http", "https") and parsed.hostname
            and parsed.username is None and parsed.password is None):
        query = [(key, value) for key, value in parse_qsl(parsed.query, keep_blank_values=True)
                 if key.casefold() not in {"key", "api_key", "apikey", "token", "access_token", "authorization"}]
        return urlunsplit((parsed.scheme, parsed.netloc, parsed.path, urlencode(query), parsed.fragment))
    return PurePosixPath(unquote(parsed.path).replace("\\", "/")).name or "로컬 문서"
