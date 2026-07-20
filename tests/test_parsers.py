"""
parsers.py가 각 API의 원본 JSON에서 필요한 필드를 정확히 추출하는지 확인하는 테스트.
실제 API 응답 대신, 각 API 문서에 명시된 구조를 그대로 본뜬 fixture 데이터를 사용한다.
"""

from parsers import parse_country_response, parse_ip_response, parse_weather_response


def test_parse_weather_response_flattens_hourly_arrays():
    """hourly.time/temperature_2m/precipitation_probability 병렬 리스트를
    "시간 1개 = 레코드 1개" 형태로 올바르게 펼치는지 확인한다."""
    raw = {
        "latitude": 37.5665,
        "longitude": 126.978,
        "hourly": {
            "time": ["2026-07-20T00:00", "2026-07-20T01:00"],
            "temperature_2m": [25.1, 24.8],
            "precipitation_probability": [10, 20],
        },
    }
    result = parse_weather_response(raw)

    assert len(result) == 2
    assert result[0] == {
        "time": "2026-07-20T00:00",
        "temperature_2m": 25.1,
        "precipitation_probability": 10,
    }


def test_parse_weather_response_empty_hourly_returns_empty_list():
    """hourly 데이터가 비어있으면 빈 리스트를 반환해야 한다(예외 발생 X)."""
    assert parse_weather_response({"hourly": {}}) == []


def test_parse_country_response_extracts_real_api_shape():
    """실제 countries.dev 응답은 name/capital이 중첩 객체가 아니라 평평한 문자열이고,
    alpha-3 코드는 REST Countries의 "cca3"가 아니라 "alpha3Code" 필드에 들어있다."""
    raw = {
        "name": "Korea (Republic of)",
        "alpha3Code": "KOR",
        "capital": "Seoul",
        "region": "Asia",
        "subregion": "Eastern Asia",
        "population": 51780579,
    }
    result = parse_country_response(raw)

    assert result["name"] == "Korea (Republic of)"
    assert result["capital"] == "Seoul"
    assert result["cca3"] == "KOR"


def test_parse_country_response_handles_list_wrapped_response():
    """응답이 단일 객체가 아니라 리스트로 감싸져 올 수도 있어, 그 경우도 처리되는지 확인한다."""
    raw = [{
        "name": "Korea (Republic of)",
        "alpha3Code": "KOR",
        "capital": "Seoul",
        "region": "Asia",
        "subregion": "Eastern Asia",
        "population": 51780579,
    }]
    result = parse_country_response(raw)
    assert result["name"] == "Korea (Republic of)"


def test_parse_country_response_handles_nested_name_defensively():
    """일부 REST Countries 계열 API는 name이 {"common", "official"} 중첩 객체로
    올 수도 있어, 방어적으로 이 형태도 처리되는지 확인한다."""
    raw = {
        "name": {"common": "South Korea", "official": "Republic of Korea"},
        "alpha3Code": "KOR",
        "capital": ["Seoul"],  # 리스트로 오는 경우도 함께 방어
        "region": "Asia",
        "subregion": "Eastern Asia",
        "population": 51780579,
    }
    result = parse_country_response(raw)

    assert result["name"] == "South Korea"
    assert result["capital"] == "Seoul"


def test_parse_ip_response_maps_camelcase_to_snake_case():
    """ip-api의 camelCase 필드명(regionName)이 우리 모델의 snake_case
    필드명(region_name)으로 올바르게 매핑되는지 확인한다."""
    raw = {
        "status": "success",
        "country": "United States",
        "regionName": "Virginia",
        "city": "Ashburn",
        "lat": 39.03,
        "lon": -77.5,
        "timezone": "America/New_York",
        "query": "8.8.8.8",
    }
    result = parse_ip_response(raw)

    assert result["region_name"] == "Virginia"
    assert result["query"] == "8.8.8.8"
