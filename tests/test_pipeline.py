"""
pipeline.py의 비동기 수집(fetch_json)과 저장/성능비교(save_and_compare) 로직을 테스트한다.
respx로 httpx 요청을 가로채서 실제 네트워크를 타지 않고도 성공/실패 케이스를 재현한다.
"""

import httpx
import pandas as pd
import pytest
import respx

from pipeline import fetch_json, save_and_compare, validate_all


@pytest.mark.asyncio
@respx.mock
async def test_fetch_json_returns_dict_on_success():
    """정상 응답(200)이면 JSON을 dict로 파싱해 반환해야 한다."""
    url = "https://example.com/api"
    respx.get(url).mock(return_value=httpx.Response(200, json={"ok": True}))

    async with httpx.AsyncClient() as client:
        result = await fetch_json(client, url)

    assert result == {"ok": True}


@pytest.mark.asyncio
@respx.mock
async def test_fetch_json_returns_none_on_http_error():
    """HTTP 500처럼 오류 상태 코드면 예외를 던지지 않고 None을 반환해야 한다."""
    url = "https://example.com/api"
    respx.get(url).mock(return_value=httpx.Response(500))

    async with httpx.AsyncClient() as client:
        result = await fetch_json(client, url)

    assert result is None


@pytest.mark.asyncio
@respx.mock
async def test_fetch_json_returns_none_on_timeout():
    """요청이 타임아웃되면 예외를 던지지 않고 None을 반환해야 한다."""
    url = "https://example.com/api"
    respx.get(url).mock(side_effect=httpx.TimeoutException("timed out"))

    async with httpx.AsyncClient() as client:
        result = await fetch_json(client, url)

    assert result is None


@pytest.mark.asyncio
@respx.mock
async def test_fetch_json_returns_none_on_invalid_json_body():
    """HTTP 상태 코드는 200이지만 응답 바디가 JSON이 아닌 경우(예: HTML 오류
    페이지)도 예외를 전파하지 않고 None을 반환해야 한다. 이 케이스를 놓치면
    asyncio.gather()로 묶인 나머지 API 요청까지 취소될 수 있다."""
    url = "https://example.com/api"
    respx.get(url).mock(
        return_value=httpx.Response(200, content=b"<html>Not JSON</html>")
    )

    async with httpx.AsyncClient() as client:
        result = await fetch_json(client, url)

    assert result is None


def test_validate_all_separates_valid_and_invalid_rows():
    """3개 소스가 섞인 raw 데이터를 검증했을 때, 통과한 레코드는 valid에,
    실패한 레코드는 errors에 정확히 분리되어 담기는지 확인한다."""
    weather_raw = {
        "hourly": {
            "time": ["2026-07-20T00:00", "2026-07-20T01:00"],
            "temperature_2m": [25.0, 24.5],
            "precipitation_probability": [10, 200],  # 두 번째 값은 범위 초과(오류)
        }
    }
    country_raw = {
        "name": "Korea (Republic of)",
        "alpha3Code": "KOR",
        "capital": "Seoul",
        "region": "Asia",
        "subregion": "Eastern Asia",
        "population": 51780579,
    }
    ip_raw = {
        "country": "United States",
        "regionName": "Virginia",
        "city": "Ashburn",
        "lat": 39.03,
        "lon": -77.5,
        "timezone": "America/New_York",
        "query": "8.8.8.8",
    }

    valid, errors = validate_all(weather_raw, country_raw, ip_raw)

    # weather 1건 성공 + country 1건 + ip 1건 = valid 3건, weather 1건 실패 = errors 1건
    assert len(valid) == 3
    assert len(errors) == 1
    assert errors[0]["source"] == "open-meteo"


def test_validate_all_country_validation_failure():
    """countries.dev 데이터가 검증에 실패하는 경우(예: population 음수)도
    올바르게 errors에 담기는지 확인한다 (기존 테스트는 weather 실패만 다룸)."""
    country_raw = {
        "name": "Korea (Republic of)",
        "alpha3Code": "KOR",
        "capital": "Seoul",
        "region": "Asia",
        "subregion": "Eastern Asia",
        "population": -1,  # 음수라 검증 실패해야 함
    }

    valid, errors = validate_all(None, country_raw, None)

    assert len(valid) == 0
    assert len(errors) == 1
    assert errors[0]["source"] == "countries.dev"


def test_validate_all_ip_validation_failure():
    """ip-api 데이터가 검증에 실패하는 경우(예: 위도 범위 초과)도
    올바르게 errors에 담기는지 확인한다 (기존 테스트는 weather 실패만 다룸)."""
    ip_raw = {
        "country": "United States",
        "regionName": "Virginia",
        "city": "Ashburn",
        "lat": 999,  # 위도 범위(-90~90) 초과라 검증 실패해야 함
        "lon": -77.5,
        "timezone": "America/New_York",
        "query": "8.8.8.8",
    }

    valid, errors = validate_all(None, None, ip_raw)

    assert len(valid) == 0
    assert len(errors) == 1
    assert errors[0]["source"] == "ip-api"


def test_save_and_compare_creates_per_source_files(tmp_path):
    """소스별로 별도의 CSV/Parquet 파일이 생성되고, 반환값에 소스별 타이밍과
    전체 합계(total)가 모두 포함되는지 확인한다."""
    valid = [
        {"source": "ip-api", "query": "8.8.8.8", "country": "US"},
        {"source": "countries.dev", "name": "South Korea", "cca3": "KOR"},
    ]

    timings = save_and_compare(valid, data_dir=str(tmp_path))

    # 소스별로 파일이 따로 생성되어야 한다 (하나로 합친 collected_data.* 아님)
    assert (tmp_path / "ip-api.csv").exists()
    assert (tmp_path / "ip-api.parquet").exists()
    assert (tmp_path / "countries_dev.csv").exists()
    assert (tmp_path / "countries_dev.parquet").exists()

    # 소스별 키 + 전체 합계(total) 키가 모두 있어야 한다
    assert set(timings.keys()) == {"ip-api", "countries.dev", "total"}
    expected_metric_keys = {
        "csv_write_sec", "csv_read_sec", "parquet_write_sec", "parquet_read_sec",
    }
    assert set(timings["ip-api"].keys()) == expected_metric_keys
    assert set(timings["total"].keys()) == expected_metric_keys
    assert all(v >= 0 for v in timings["total"].values())


def test_save_and_compare_drops_all_nan_columns_per_source(tmp_path):
    """서로 다른 스키마의 레코드를 합쳐도, 소스별로 나눈 뒤에는 그 소스가
    쓰지 않는 컬럼(전부 NaN)이 파일에 남지 않아야 한다."""
    valid = [
        {"source": "ip-api", "query": "8.8.8.8", "lat": 39.03},
        {"source": "countries.dev", "name": "South Korea", "lat": None},
    ]

    save_and_compare(valid, data_dir=str(tmp_path))

    ip_df = pd.read_csv(tmp_path / "ip-api.csv")
    country_df = pd.read_csv(tmp_path / "countries_dev.csv")

    assert "name" not in ip_df.columns  # ip-api에는 없는 컬럼
    assert "query" not in country_df.columns  # countries.dev에는 없는 컬럼


def test_save_and_compare_unknown_source_uses_dropna_fallback(tmp_path):
    """SOURCE_MODELS에 없는 미지의 소스가 들어오면, 모델 필드 기준 고정이
    아니라 dropna(전부 NaN인 컬럼 제거) 방식으로 방어적으로 처리되는지 확인한다."""
    valid = [
        {"source": "unknown-api", "field_a": "value1", "field_b": None},
        {"source": "unknown-api", "field_a": "value2", "field_b": None},
    ]

    save_and_compare(valid, data_dir=str(tmp_path))

    df = pd.read_csv(tmp_path / "unknown-api.csv")
    assert "field_a" in df.columns
    assert "field_b" not in df.columns  # 전부 NaN이라 dropna로 제거됨
