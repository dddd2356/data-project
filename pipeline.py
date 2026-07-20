"""
================================================================================
 시스템명   : 외부 API 비동기 수집·검증 파이프라인
 과제명     : Python_Day1종합실습
 최초 작성일 : 2026-07-20
 작성자     : 오영현
 버전       : v1.0
================================================================================
[전체 설명]
  Open-Meteo(서울 3일 시간대별 기온·강수확률), countries.dev(한국 국가 정보),
  ip-api(IP 기반 지역 정보) 3개 API를 asyncio + httpx로 동시에 수집하고,
  Pydantic v2 모델로 타입·범위를 검증한 뒤, 검증 통과 데이터를 API 소스별로
  CSV와 Parquet 두 형식으로 저장하며 읽기/쓰기 성능을 비교하는 스크립트입니다.

    1) fetch_all()        : httpx.AsyncClient + asyncio.gather()로 3개 API 동시 수집
    2) validate_all()     : parsers.py로 필드 추출 후 models.py 스키마로 검증
                             (valid/errors 분리, ValidationError만 잡음)
    3) save_and_compare() : 검증 통과 데이터를 API 소스(날씨/국가/IP)별로 나눠
                             각각 CSV/Parquet으로 저장하고 쓰기/읽기 소요 시간을
                             측정해 비교 (스키마가 다른 데이터를 한 테이블에
                             합치지 않는 tidy data 원칙 적용)

[변경 이력]
  - v1.0 : 최초 작성
           -> 3개 API 비동기 동시 수집 + Pydantic v2 검증 + CSV/Parquet 저장·성능비교
           -> countries.dev의 alpha-3 코드 필드명 차이 대응 (자세한 이유는
              models.py의 CountryRecord.cca3 필드 설명 참고)
           -> fetch_json()이 JSON 파싱 실패(json.JSONDecodeError)도 함께
              처리하도록 수정 (자세한 이유는 fetch_json() docstring 참고)
           -> save_and_compare()를 API 소스별 분리 저장 + 모델 필드 기준
              컬럼 고정 방식으로 변경 (자세한 이유는 save_and_compare()
              docstring 참고)
================================================================================
"""

import asyncio
import logging
import os
import time

import httpx
import pandas as pd
from pydantic import ValidationError

from models import CountryRecord, IPRecord, WeatherRecord
from parsers import parse_country_response, parse_ip_response, parse_weather_response

logger = logging.getLogger(__name__)

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
DATA_DIR = os.path.join(BASE_DIR, "data")

OPEN_METEO_URL = (
    "https://api.open-meteo.com/v1/forecast"
    "?latitude=37.5665&longitude=126.9780"
    "&hourly=temperature_2m,precipitation_probability"
    "&forecast_days=3&timezone=Asia/Seoul"
)
COUNTRIES_URL = "https://countries.dev/alpha/KOR"
IP_API_URL = "http://ip-api.com/json/8.8.8.8"

REQUEST_TIMEOUT = 10.0

# source 값(로그·파일명에 쓰이는 문자열)과 그에 대응하는 Pydantic 모델을
# 매핑한다. save_and_compare()가 소스별로 저장할 때, 데이터에 우연히
# 존재하는 컬럼이 아니라 이 모델이 정의한 필드 목록을 기준으로 컬럼을
# 고정하기 위해 사용한다.
SOURCE_MODELS = {
    "open-meteo": WeatherRecord,
    "countries.dev": CountryRecord,
    "ip-api": IPRecord,
}


# --------------------------------------------------------------------------
# 1) 비동기 수집 (asyncio + httpx, asyncio.gather로 동시 요청)
# --------------------------------------------------------------------------
async def fetch_json(client: httpx.AsyncClient, url: str) -> dict | None:
    """
    단일 URL을 비동기로 요청해 JSON을 반환한다.

    - 타임아웃(httpx.TimeoutException), 연결 실패 등 네트워크 오류
      (httpx.HTTPError)를 잡아 None을 반환하고 로그를 남긴다.
    - HTTP 상태 코드가 4xx/5xx면 raise_for_status()가 예외를 던지므로
      이것도 httpx.HTTPError로 함께 처리된다.
    - 상태 코드는 200이지만 응답 바디가 JSON이 아닌 경우(예: HTML 오류
      페이지)도 있을 수 있다. 이때 response.json()이 던지는
      json.JSONDecodeError는 ValueError의 서브클래스라서 httpx.HTTPError로는
      안 잡히므로, ValueError도 함께 처리한다. 이 처리가 없으면 asyncio.gather()
      로 묶인 나머지 두 API 요청까지 예외가 전파되어 취소될 수 있어,
      "하나가 실패해도 나머지는 정상 수집한다"는 설계 의도가 깨진다.
    """
    try:
        response = await client.get(url, timeout=REQUEST_TIMEOUT)
        response.raise_for_status()
        return response.json()
    except httpx.TimeoutException:
        logger.error("요청 시간 초과: %s", url)
        return None
    except (httpx.HTTPError, ValueError) as e:
        logger.error("요청 실패 또는 응답 파싱 실패 (%s): %s", url, e)
        return None


async def fetch_all() -> tuple[dict | None, dict | None, dict | None]:
    """
    3개 API(Open-Meteo, countries.dev, ip-api)를 asyncio.gather()로
    동시에 요청한다. 하나가 실패해도 나머지 결과는 그대로 받을 수 있도록
    fetch_json() 내부에서 이미 예외를 처리해 None으로 반환하게 되어 있다.
    """
    async with httpx.AsyncClient() as client:
        weather_raw, country_raw, ip_raw = await asyncio.gather(
            fetch_json(client, OPEN_METEO_URL),
            fetch_json(client, COUNTRIES_URL),
            fetch_json(client, IP_API_URL),
        )
    return weather_raw, country_raw, ip_raw


# --------------------------------------------------------------------------
# 2) Pydantic v2 스키마 검증 (valid / errors 분리)
# --------------------------------------------------------------------------
def validate_all(
    weather_raw: dict | None,
    country_raw: dict | None,
    ip_raw: dict | None,
) -> tuple[list[dict], list[dict]]:
    """
    수집한 원본 JSON에서 필요한 필드를 추출(parsers.py)한 뒤,
    각 Pydantic 모델로 검증한다.

    - 성공: model_dump()로 dict화하여 valid 리스트에 추가
    - 실패: ValidationError를 잡아 {"source", "row", "error"} 형태로
      errors 리스트에 추가
    """
    valid: list[dict] = []
    errors: list[dict] = []

    if weather_raw is not None:
        for row in parse_weather_response(weather_raw):
            try:
                record = WeatherRecord(**row)
                valid.append(record.model_dump())
            except ValidationError as e:
                errors.append({"source": "open-meteo", "row": row, "error": str(e)})
                logger.error("날씨 데이터 검증 실패 (row=%s): %s", row, e)

    if country_raw is not None:
        row = parse_country_response(country_raw)
        try:
            record = CountryRecord(**row)
            valid.append(record.model_dump())
        except ValidationError as e:
            errors.append({"source": "countries.dev", "row": row, "error": str(e)})
            logger.error("국가 데이터 검증 실패 (row=%s): %s", row, e)

    if ip_raw is not None:
        row = parse_ip_response(ip_raw)
        try:
            record = IPRecord(**row)
            valid.append(record.model_dump())
        except ValidationError as e:
            errors.append({"source": "ip-api", "row": row, "error": str(e)})
            logger.error("IP 데이터 검증 실패 (row=%s): %s", row, e)

    return valid, errors


# --------------------------------------------------------------------------
# 3) 결과 저장(CSV/Parquet) + 읽기/쓰기 성능 비교
# --------------------------------------------------------------------------
def save_and_compare(valid: list[dict], data_dir: str = DATA_DIR) -> dict:
    """
    검증 통과 데이터를 API 소스(source)별로 나눠, 각각 CSV와 Parquet
    두 형식으로 저장하고 쓰기/읽기 소요 시간을 측정한다.

    날씨/국가/IP는 스키마(컬럼 구성)가 서로 다른 데이터라서 하나의 표에
    억지로 합치면 각 레코드에 해당 소스가 안 쓰는 컬럼이 전부 결측치
    (NaN)로 채워진다("tidy data" 원칙 위반). 이를 피하기 위해 source
    값 기준으로 그룹을 나눠 소스별 파일로 저장한다.

    컬럼 목록은 "이 그룹 안에서 우연히 전부 NaN인 컬럼을 제거"하는
    방식(dropna)이 아니라, 각 소스에 대응하는 Pydantic 모델의 필드 목록을
    그대로 사용한다. dropna 방식은 데이터에 따라 결과가 달라지는 문제가
    있다 — 예를 들어 국가/IP처럼 1건짜리 소스는 필드 하나만 비어 있어도
    그 컬럼 전체가 통째로 사라져서, 실행할 때마다 출력 파일의 컬럼 구성이
    달라질 수 있다(나중에 이 파일을 합쳐 읽는 코드가 있다면 KeyError로
    이어질 수 있음). 모델 필드 목록 기준으로 고정하면 데이터 내용과
    무관하게 항상 동일한 컬럼 구성을 보장한다.

    반환하는 dict는 {source: {csv_write_sec, csv_read_sec,
    parquet_write_sec, parquet_read_sec}} 형태이며, 전체 합계는
    "total" 키에 별도로 담는다.

    참고: 국가/IP처럼 1건짜리 소스는 Parquet 쓰기/읽기가 CSV보다 오히려
    느리게 나올 수 있다. 이는 버그가 아니라, 데이터가 매우 작을 때는
    Parquet의 스키마·메타데이터 저장 오버헤드가 압축 이점보다 커지기
    때문에 생기는 정상적인 현상이다. Parquet은 데이터가 커질수록(수만~
    수백만 행) 진가를 발휘한다.
    """
    os.makedirs(data_dir, exist_ok=True)
    df = pd.DataFrame(valid)

    timings: dict = {}
    total = {"csv_write_sec": 0.0, "csv_read_sec": 0.0,
             "parquet_write_sec": 0.0, "parquet_read_sec": 0.0}

    for source, group in df.groupby("source"):
        model_cls = SOURCE_MODELS.get(source)
        if model_cls is not None:
            # 모델이 정의한 필드 목록으로 컬럼을 고정한다. 데이터에 없는
            # 필드는 reindex가 NaN으로 채워주고, 모델에 없는 컬럼(다른
            # 소스의 필드가 섞여 들어온 경우)은 자동으로 제외된다.
            columns = list(model_cls.model_fields.keys())
            group = group.reindex(columns=columns)
        else:
            # 알 수 없는 소스(모델이 없는 경우)에 대한 방어적 fallback.
            group = group.dropna(axis=1, how="all")

        safe_name = source.replace(".", "_")
        csv_path = os.path.join(data_dir, f"{safe_name}.csv")
        parquet_path = os.path.join(data_dir, f"{safe_name}.parquet")

        start = time.perf_counter()
        group.to_csv(csv_path, index=False, encoding="utf-8")
        csv_write_sec = time.perf_counter() - start

        start = time.perf_counter()
        group.to_parquet(parquet_path, index=False)
        parquet_write_sec = time.perf_counter() - start

        start = time.perf_counter()
        _ = pd.read_csv(csv_path)
        csv_read_sec = time.perf_counter() - start

        start = time.perf_counter()
        _ = pd.read_parquet(parquet_path)
        parquet_read_sec = time.perf_counter() - start

        timings[source] = {
            "csv_write_sec": csv_write_sec,
            "csv_read_sec": csv_read_sec,
            "parquet_write_sec": parquet_write_sec,
            "parquet_read_sec": parquet_read_sec,
        }
        total["csv_write_sec"] += csv_write_sec
        total["csv_read_sec"] += csv_read_sec
        total["parquet_write_sec"] += parquet_write_sec
        total["parquet_read_sec"] += parquet_read_sec

        logger.info(
            "[%s] 성능 비교 (초) - CSV 쓰기: %.6f / 읽기: %.6f | Parquet 쓰기: %.6f / 읽기: %.6f",
            source, csv_write_sec, csv_read_sec, parquet_write_sec, parquet_read_sec,
        )

    timings["total"] = total
    logger.info(
        "전체 합계 (초) - CSV 쓰기: %.6f / 읽기: %.6f | Parquet 쓰기: %.6f / 읽기: %.6f",
        total["csv_write_sec"], total["csv_read_sec"],
        total["parquet_write_sec"], total["parquet_read_sec"],
    )
    return timings


async def main() -> None:
    """전체 파이프라인을 순서대로 실행하고 각 단계 결과를 로그로 출력한다."""
    logger.info("=" * 60)
    logger.info("1) 3개 API 비동기 동시 수집 시작")
    weather_raw, country_raw, ip_raw = await fetch_all()
    logger.info(
        "수집 결과 - 날씨: %s, 국가: %s, IP: %s",
        "성공" if weather_raw else "실패",
        "성공" if country_raw else "실패",
        "성공" if ip_raw else "실패",
    )

    logger.info("=" * 60)
    logger.info("2) Pydantic 스키마 검증 (valid/errors 분리)")
    valid, errors = validate_all(weather_raw, country_raw, ip_raw)
    logger.info("valid: %d건, errors: %d건", len(valid), len(errors))

    if not valid:
        logger.error("검증 통과 데이터가 없어 저장을 건너뜁니다.")
        return

    logger.info("=" * 60)
    logger.info("3) CSV/Parquet 저장 및 성능 비교")
    save_and_compare(valid)
    logger.info("=" * 60)


if __name__ == "__main__":
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s [%(levelname)s] %(message)s",
        datefmt="%Y-%m-%d %H:%M:%S",
    )
    asyncio.run(main())
