"""
각 API의 원본 JSON 응답에서, Pydantic 모델 검증에 필요한 필드만 추출한다.
API마다 응답 구조가 달라서(중첩 dict, list 등) 이 단계에서 평평한(flat)
dict 형태로 미리 정리해두면 검증 단계(models.py)가 단순해진다.
"""

from typing import Any


def parse_weather_response(raw: dict) -> list[dict]:
    """
    Open-Meteo 응답에서 시간대별 기온·강수확률을 추출한다.

    원본 응답의 hourly.time, hourly.temperature_2m,
    hourly.precipitation_probability는 서로 인덱스가 맞는 병렬 리스트라서,
    zip으로 묶어 "시간 1개 = 레코드 1개" 형태로 펼친다(flatten).
    """
    hourly = raw.get("hourly", {})
    times = hourly.get("time", [])
    temps = hourly.get("temperature_2m", [])
    precip = hourly.get("precipitation_probability", [])

    return [
        {"time": t, "temperature_2m": temp, "precipitation_probability": p}
        for t, temp, p in zip(times, temps, precip)
    ]


def parse_country_response(raw: Any) -> dict:
    """
    countries.dev 응답에서 국가 정보를 추출한다.

    실제 응답은 REST Countries v3.1과 필드명이 다르다(예: alpha-3 코드가
    "cca3"가 아니라 "alpha3Code", name/capital도 중첩 객체가 아니라
    평평한(flat) 문자열). 응답이 리스트로 올 수도, 단일 객체로 올 수도
    있어 두 경우를 모두 처리하고, name/capital이 혹시 중첩된 형태로
    오는 경우도 대비해 방어적으로 처리한다.
    """
    data = raw[0] if isinstance(raw, list) else raw

    name = data.get("name")
    if isinstance(name, dict):
        name = name.get("common") or name.get("official")

    capital = data.get("capital")
    if isinstance(capital, list):
        capital = capital[0] if capital else None

    return {
        "name": name,
        # API 원본 필드명은 "alpha3Code"지만, 우리 모델(CountryRecord)의
        # 필드명은 관용적으로 더 널리 쓰이는 "cca3"로 통일해서 매핑한다.
        "cca3": data.get("alpha3Code"),
        "capital": capital,
        "region": data.get("region"),
        "subregion": data.get("subregion"),
        "population": data.get("population"),
    }


def parse_ip_response(raw: dict) -> dict:
    """ip-api 응답에서 IP 기반 지역 정보를 추출한다."""
    return {
        "query": raw.get("query"),
        "country": raw.get("country"),
        "region_name": raw.get("regionName"),
        "city": raw.get("city"),
        "lat": raw.get("lat"),
        "lon": raw.get("lon"),
        "timezone": raw.get("timezone"),
    }
