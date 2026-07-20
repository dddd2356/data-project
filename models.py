"""
================================================================================
 시스템명   : 외부 API 비동기 수집·검증 파이프라인 - 데이터 모델
 과제명     : Python_Day1종합실습
 최초 작성일 : 2026-07-20
 작성자     : 오영현
 버전       : v1.0
================================================================================
[전체 설명]
  Open-Meteo(날씨), countries.dev(국가 정보), ip-api(IP 위치 정보) 3개 API의
  응답 중 필요한 필드만 추출해 검증하는 Pydantic v2 모델을 정의한다.

  - WeatherRecord  : Open-Meteo 시간대별 기온·강수확률 (1시간 = 1레코드)
  - CountryRecord  : countries.dev 국가 정보 (국가당 1레코드)
  - IPRecord       : ip-api IP 기반 지역 정보 (IP당 1레코드)

  모든 모델에 source 필드를 두어, 어느 API에서 온 레코드인지 구분하고
  저장 단계(pipeline.py의 save_and_compare)에서 이 값 기준으로 그룹핑해
  API별로 별도 파일에 저장할 수 있도록 한다.
================================================================================
"""

from datetime import datetime

from pydantic import BaseModel, Field


class WeatherRecord(BaseModel):
    """
    Open-Meteo 시간대별 기온·강수확률 레코드.

    - time                     : 관측 시각 (ISO 8601 문자열 -> datetime으로 파싱)
    - temperature_2m           : 지상 2m 기온(°C). 현실적인 범위(-90~60)로 제한
    - precipitation_probability: 강수확률(%). 0~100 범위여야 함
    """
    source: str = "open-meteo"
    time: datetime
    temperature_2m: float = Field(ge=-90, le=60)
    precipitation_probability: int = Field(ge=0, le=100)


class CountryRecord(BaseModel):
    """
    countries.dev 국가 정보 레코드 (KOR 등 alpha-3 코드 기준 조회 결과).

    - name       : 국가 공식/일반 명칭
    - cca3       : ISO 3166-1 alpha-3 코드 (정확히 3글자).
                   countries.dev의 실제 응답 필드명은 "alpha3Code"이지만,
                   이 모델은 REST Countries 계열에서 관용적으로 쓰이는
                   "cca3"라는 이름을 그대로 채택했다. API 원본 필드명을
                   그대로 쓰지 않는 이유는, 나중에 API를 바꾸거나 API가
                   필드명을 바꿔도 이 모델과 이걸 쓰는 코드는 그대로 두고
                   parsers.py의 매핑 부분만 고치면 되게 하기 위함이다.
    - capital    : 수도 (없는 경우도 있어 Optional)
    - region     : 대륙 단위 지역
    - subregion  : 세부 지역 (없을 수 있어 Optional)
    - population : 인구 (0 이상)
    """
    source: str = "countries.dev"
    name: str = Field(min_length=1)
    cca3: str = Field(min_length=3, max_length=3)
    capital: str | None = None
    region: str = Field(min_length=1)
    subregion: str | None = None
    population: int = Field(ge=0)


class IPRecord(BaseModel):
    """
    ip-api IP 기반 지역 정보 레코드.

    - query    : 조회한 IP 주소
    - country  : 국가명
    - region_name : 지역/주 이름
    - city     : 도시명
    - lat, lon : 위도·경도 (현실적인 지리 좌표 범위로 제한)
    - timezone : IANA 타임존 문자열
    """
    source: str = "ip-api"
    query: str = Field(min_length=1)
    country: str = Field(min_length=1)
    region_name: str = Field(min_length=1)
    city: str = Field(min_length=1)
    lat: float = Field(ge=-90, le=90)
    lon: float = Field(ge=-180, le=180)
    timezone: str = Field(min_length=1)
