# 외부 API 비동기 수집·검증 파이프라인

Open-Meteo(서울 3일 시간대별 기온·강수확률), countries.dev(한국 국가 정보), ip-api(IP 기반 지역 정보) 3개 API를 `asyncio` + `httpx`로 동시에 수집하고, Pydantic v2 스키마로 검증한 뒤 CSV/Parquet 두 형식으로 저장하며 읽기·쓰기 성능을 비교하는 파이프라인입니다.

## 사용 API

| API | 용도 | 엔드포인트 |
|---|---|---|
| Open-Meteo | 서울 3일 시간대별 기온·강수확률 | `https://api.open-meteo.com/v1/forecast?latitude=37.5665&longitude=126.9780&hourly=temperature_2m,precipitation_probability&forecast_days=3&timezone=Asia/Seoul` |
| countries.dev | 한국(KOR) 국가 정보 | `https://countries.dev/alpha/KOR` |
| ip-api | IP(8.8.8.8) 기반 지역 정보 | `http://ip-api.com/json/8.8.8.8` |

## 프로젝트 구조

```
.
├── pipeline.py          # 비동기 수집 -> 검증 -> 저장/성능비교 파이프라인
├── models.py             # Pydantic v2 스키마 (WeatherRecord/CountryRecord/IPRecord)
├── parsers.py             # API 원본 JSON -> 모델 입력용 flat dict 변환
├── requirements.txt        # 의존 패키지 목록
├── pyproject.toml          # pytest/ruff 설정
├── tests/
│   ├── conftest.py
│   ├── test_models.py       # Pydantic 스키마 검증 규칙 테스트
│   ├── test_parsers.py      # 응답 파싱(필드 추출) 테스트
│   └── test_pipeline.py      # 비동기 수집(respx mock) + 저장/성능비교 테스트
└── data/                 # 실행 시 생성되는 CSV/Parquet 출력물 (git 추적 제외)
```

## 환경 준비

```bash
python3 -m venv .venv
source .venv/bin/activate      # Windows: .venv\Scripts\activate
pip install -r requirements.txt
```

## 실행

```bash
python pipeline.py
```

파이프라인은 다음 순서로 동작합니다.

1. **비동기 동시 수집** — `httpx.AsyncClient` + `asyncio.gather()`로 3개 API를 동시에 요청. 개별 요청은 타임아웃/HTTP 오류/JSON 파싱 오류를 모두 잡아 `None`으로 반환하므로, 하나가 실패해도 나머지 두 개는 정상 수집됩니다.
2. **Pydantic v2 스키마 검증** — `parsers.py`가 API별 원본 JSON에서 필요한 필드만 추출하고, `models.py`의 `WeatherRecord` / `CountryRecord` / `IPRecord`로 타입·범위를 검증합니다. 검증 실패 건은 예외(`ValidationError`)로 잡아 valid/errors로 분리합니다.
3. **저장 및 성능 비교** — 검증 통과 데이터를 API 소스별로 나눠 CSV·Parquet 두 형식으로 저장하고, 각각의 쓰기/읽기 소요 시간을 측정해 로그로 출력합니다.

## 데이터 모델 (Pydantic v2)

| 모델 | 소스 | 주요 검증 규칙 |
|---|---|---|
| `WeatherRecord` | open-meteo | `temperature_2m` -90~60℃, `precipitation_probability` 0~100% |
| `CountryRecord` | countries.dev | `cca3` 정확히 3글자, `population` 0 이상 |
| `IPRecord` | ip-api | `lat` -90~90, `lon` -180~180 |

범위를 벗어나거나 타입이 맞지 않는 값은 `pydantic.ValidationError`로 감지되어 저장 대상에서 제외되고, 원인과 함께 로그로 남습니다.

## 저장 및 성능 비교

날씨/국가/IP는 서로 컬럼 구성이 다른 데이터라, 하나의 표로 합치지 않고 **소스별로 별도 CSV/Parquet 파일**(`data/open-meteo.*`, `data/countries_dev.*`, `data/ip-api.*`)로 저장합니다. 컬럼 목록은 데이터 내용과 무관하게 각 Pydantic 모델의 필드 목록을 그대로 사용해, 실행마다 결측치 여부에 따라 컬럼이 사라지는 일이 없도록 고정했습니다.

실제 실행 결과(초 단위, `time.perf_counter()` 측정):

| 소스 | CSV 쓰기 | CSV 읽기 | Parquet 쓰기 | Parquet 읽기 |
|---|---|---|---|---|
| countries.dev (1행) | 0.001612 | 0.000842 | 0.026458 | 0.029129 |
| ip-api (1행) | 0.000298 | 0.000311 | 0.000544 | 0.000629 |
| open-meteo (72행) | 0.000555 | 0.000246 | 0.000650 | 0.000871 |
| **합계** | **0.002466** | **0.001399** | **0.027652** | **0.030629** |

- 이번 실행에서는 데이터 건수가 워낙 적어(최대 72행) CSV가 Parquet보다 오히려 빠르게 나왔습니다. 이는 Parquet의 스키마/메타데이터 저장 오버헤드가 소규모 데이터에서는 압축·컬럼형 저장의 이점보다 크기 때문에 생기는 정상적인 현상이며, 데이터가 수만~수백만 행 규모로 커지면 Parquet이 유리해집니다.
- `countries.dev`는 1행뿐인데도 Parquet 쓰기/읽기가 상대적으로 느린데, 역시 같은 이유(고정 오버헤드)입니다.

## 테스트 및 코드 스타일

```bash
pytest -q         # 25 passed
ruff check .        # All checks passed!
```

- `test_models.py` : 각 Pydantic 모델의 범위·타입 검증 규칙(정상/비정상 값)을 테스트합니다.
- `test_parsers.py` : API 원본 응답(중첩 구조, camelCase 필드 등)에서 필요한 필드를 올바르게 추출하는지 테스트합니다.
- `test_pipeline.py` : `respx`로 HTTP 요청을 모킹해 네트워크 성공/타임아웃/오류 케이스와, 소스별 저장·성능비교 로직을 테스트합니다.

## 실행 환경

- Python 3.11
- 주요 패키지: `httpx`, `pydantic>=2.0`, `pandas`, `pyarrow`, `pytest`, `pytest-asyncio`, `respx`, `ruff` (`requirements.txt` 참고)
