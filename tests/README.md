# 테스트 실행

프로젝트 루트에서 실행합니다. FastAPI·Streamlit·Chroma를 포함한 의존성이 필요합니다.

~~~powershell
.\.venv\Scripts\python.exe -X utf8 -m unittest discover -s tests/unit -v
~~~

2026-10-22 최종 실행: **98개 통과, 19.454초**. 실제 임시 Chroma를 사용하는 검사 3개도 실행됐습니다. 채팅 모델·HTTP 응답은 테스트 대역을 사용하며 외부 API를 호출하지 않습니다.

| 파일 | 검증 내용 |
| --- | --- |
| test_pdf_chunking.py | PDF 출처·페이지, OCR 캐시, 실패한 추출 처리 |
| test_store.py | 환경 설정, 컬렉션 분리, 영속 저장, 임베딩 모델 변경 거부 |
| test_indexing.py | 중복 없는 갱신, 오래된 청크 정리, 부분 실패 복구 |
| test_index_scripts.py | 두 저장소 연결, 모든 PDF 페이지 전달, dry-run, 실패 종료 |
| test_bge_m3.py | 토큰 길이, GPU 필요 조건, 컬렉션 분리. 실제 GPU 실행은 아님 |
| test_retrieval.py | 고정 메타데이터, 항목 필터, 유사도/MMR, 중복 제거, top_k=0 |
| test_application.py | 그래프·인용·검색어·후보·조건·캐시·HTTP 정책, 형식 오류 1회 재시도 |
| test_interfaces.py | FastAPI 계약·오류 비노출, 출처 기록, 문서 묶음 재사용, 평가, Streamlit 위젯 |

특정 테스트만 실행하려면 -p test_application.py처럼 지정합니다. 파일/저장소는 임시 디렉터리를 사용합니다.

## 브라우저 검사

Playwright가 필요합니다. 이 환경의 검증 버전은 1.64.0이며 설치된 Microsoft Edge를 headless 모드로 사용했습니다.

~~~powershell
.\.venv\Scripts\python.exe -m pip install playwright
.\.venv\Scripts\python.exe -X utf8 -m unittest discover -s tests/browser -v
~~~

최종 결과: **1개 통과, 4.168초**. 한 시나리오 안에서 채팅·근거 펼치기·식물별 기록 복원·조건 검색·관리 가이드·오류 표시·모바일 배치를 확인합니다. 브라우저 요청은 FastAPI TestClient로 전달하고 모델은 테스트 대역을 사용합니다. 공개 서버나 실제 외부 API는 실행하지 않습니다.

검사 중 docs/screenshots/frontend_desktop.png와 frontend_mobile.png를 갱신합니다. 다른 브라우저는 PLAYWRIGHT_BROWSER_CHANNEL로 지정합니다. Windows 외 환경은 Playwright Chromium 설치가 필요합니다.

## 실제 연결 검사

아래 명령은 명시적으로 실행할 때만 실제 모델/API를 호출합니다.

~~~powershell
.\.venv\Scripts\python.exe -X utf8 -m scripts.check_services --chat --wikipedia
.\.venv\Scripts\python.exe -X utf8 -m scripts.check_application
.\.venv\Scripts\python.exe -X utf8 -m scripts.evaluate_rag --item-id plant-0001
~~~

check_runtime과 evaluate_rag --dry-run은 외부 모델을 호출하지 않습니다. 실제 결과와 자동 검사 범위의 차이는 [검증 기록](../docs/validation.md)에 설명했습니다.
