# 식물 메타데이터 100개

실제 데이터는 `data/raw/items.json`에 있다. `data/raw/items.example.json`과 같은 키 구조를 사용한다.
몬스테라, 스킨답서스, 관음죽 등 식물·품종 항목 100개를 담았으며 ID는 `plant-0001`부터 `plant-0100`까지다.

자료 확인일: 2026-10-21.
출처: 농촌진흥청 농사로의 실내식물 상세 웹페이지.
이번 파일은 공개 페이지를 확인해 정리한 데이터이며, 인증 API에서 내려받은 원본 XML은 아니다.
각 항목의 `source.uri`에서 해당 식물의 출처를 확인할 수 있다.

## 필드에 담은 내용

| JSON 필드 | 내용 |
| --- | --- |
| `plant_id` | 프로젝트 내부의 고유 ID |
| `name` | 농사로 상세 페이지의 식물 이름 |
| `scientific_name` | 농사로의 학명 표기 |
| `category` | 농사로의 분류: 잎보기식물, 꽃보기식물 등 |
| `attributes.light` | 광요구도와 Lux 범위 |
| `attributes.watering` | 계절별 물주기를 하나의 문자열로 정리 |
| `attributes.temperature` | 생육적온. 겨울 최저온도와 구분 |
| `attributes.humidity` | 습도 범위 |
| `attributes.toxicity` | 원문이 반려동물에 대해 직접 언급한 정보 |
| `source` | 출처 제목, 상세 페이지 주소, 출처 유형 |

학명은 원문 표기를 유지했다. 동의명, 원예품종, 여러 종을 묶은 `spp.` 표기가 포함되므로
이 파일의 100개 항목이 모두 서로 다른 생물학적 종을 뜻하지는 않는다.
최신 학명으로의 교정은 별도 작업이다.

`source.source_type`의 `item_metadata`는 예시와 동일하게 항목 메타데이터라는 역할을 나타낸다.
실제 정보 제공 기관과 페이지는 `source.title`과 `source.uri`에 기록했다.
웹페이지 자료이므로 `source.page`는 `null`이다.

## 빈 값의 의미

`null`은 확인할 수 없거나 추가 검토가 필요하다는 뜻이다. 독성이 없다는 뜻이 아니다.

| 속성 | null 개수 | 이유 |
| --- | ---: | --- |
| `light` | 0 | 100개 항목의 광요구도 확인 |
| `watering` | 1 | 아스플레니움의 원문에 침수 상태의 물주기가 표시되어 추가 확인 필요 |
| `temperature` | 1 | 소피아 고무나무의 생육적온 미기재 |
| `humidity` | 1 | 나한송의 습도 미기재 |
| `toxicity` | 95 | 반려동물에 대한 직접적인 근거 미확인 |

반려동물 관련 정보가 있는 5개 항목은 드라세나 드라코, 드라세나 맛상게아나,
드라세나 '콤팩타', 산세베리아, 스킨답서스다.
반려견·반려묘를 구분하지 않은 원문은 그 한계를 문자열에 함께 적었다.
사람 대상 독성, 일반적인 '독성 있음/없음'을 반려동물 안전성으로 바꾸지 않았다.

시클라멘은 여름 물주기가 미기재되어 `watering` 문자열에 이를 표시했다.
수염 틸란드시아는 계절별 토양 관수 정보 대신 원문의 특별관리에 나온 분무 방법을 사용했다.
물주기는 원문의 조건을 정리한 것으로, 임의의 '며칠에 한 번' 주기를 추가하지 않았다.

확인한 [농사로 상세 페이지](https://www.nongsaro.go.kr/portal/ps/psz/psza/contentSub.ps?cntntsNo=12966&menuId=PS00376)에는
공공누리 제4유형(출처표시·상업적 이용금지·변경금지) 안내가 있다.

## 읽는 방법

프로젝트 루트에서 다음 코드로 100개를 읽을 수 있다.

```python
from pathlib import Path
from src.data.loader import load_items

plants = load_items(Path("data/raw/items.json"))
print(len(plants))  # 100
```

`load_items`는 JSON의 `plant_id`와 `name`을 내부 `DomainItem`의 `item_id`와 `title`로 연결한다.
학명과 분류는 내부 객체의 `attributes`에 함께 들어간다.

검증 완료: JSON 구문, 예시와 같은 키 구조, 100개 항목, ID·이름·농사로 콘텐츠 ID 중복 없음,
100개 전체의 `DomainItem` 변환 및 속성·출처 보존.

