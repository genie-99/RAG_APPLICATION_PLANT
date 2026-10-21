import os

from openai import OpenAI

from src.config import load_environment


def main() -> None:
    # 프로젝트 루트의 .env를 읽습니다.
    load_environment()

    api_key = os.getenv("gms_key", "").strip()

    if not api_key:
        raise ValueError(".env에 gms_key를 설정해주세요.")

    # GMS 주소와 GMS 키를 사용합니다.
    with OpenAI(
        api_key=api_key,
        base_url="https://gms.ssafy.io/gmsapi/api.openai.com/v1",
        timeout=30.0,
        max_retries=0,
    ) as client:
        response = client.responses.create(
            model="gpt-4.1",
            input="한국어로 짧게 인사해줘.",
            max_output_tokens=100,
        )

        print(response.output_text)


if __name__ == "__main__":
    main()