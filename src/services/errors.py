"""화면·API·CLI에 전달할 오류 안내. 원본 예외의 응답 본문을 노출하지 않는다."""
from src.collectors.http import CollectionError
from src.llm import ModelError, ModelOutputError


def public_error(error: Exception) -> str:
    if isinstance(error, (ModelError, CollectionError)):
        return str(error)
    if isinstance(error, ModelOutputError):
        return "모델 응답을 검증하지 못했습니다. 질문을 구체적으로 작성해 다시 시도하세요."
    if isinstance(error, ModuleNotFoundError):
        return "실행에 필요한 패키지가 없습니다. 가상환경에 프로젝트 의존성을 설치하세요."
    if isinstance(error, FileNotFoundError):
        return "입력 데이터 파일이 없습니다. 설정한 식물 목록과 문서 경로를 확인하세요."
    if isinstance(error, LookupError):
        return "선택한 식물 또는 색인을 찾을 수 없습니다. 식물 정보를 먼저 색인하세요."
    if isinstance(error, ValueError):
        return "입력 또는 설정을 확인하세요. 모델명·API 키·임베딩 저장소와 데이터 형식이 올바라야 합니다."
    return "요청을 처리하지 못했습니다. 모델·문서 출처·저장소 연결을 확인하고 다시 시도하세요."
