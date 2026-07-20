"""
models.py의 Pydantic v2 스키마 검증 규칙이 의도대로 동작하는지 확인하는 테스트.
실제 API를 호출하지 않고, 정상/비정상 값을 직접 만들어 검증한다.
"""

import pytest
from pydantic import ValidationError

from models import CountryRecord, IPRecord, WeatherRecord


class TestWeatherRecord:
    """WeatherRecord의 기온·강수확률 범위 검증 규칙을 테스트한다."""

    def test_valid_record_passes(self):
        """정상 범위 값이면 검증을 통과하고 source 기본값도 채워져야 한다."""
        record = WeatherRecord(
            time="2026-07-20T00:00",
            temperature_2m=25.3,
            precipitation_probability=40,
        )
        assert record.temperature_2m == 25.3
        assert record.source == "open-meteo"

    def test_precipitation_probability_over_100_rejected(self):
        """강수확률은 100을 넘을 수 없으므로 150을 넣으면 실패해야 한다."""
        with pytest.raises(ValidationError):
            WeatherRecord(
                time="2026-07-20T00:00",
                temperature_2m=25.3,
                precipitation_probability=150,  # 범위(0~100) 초과
            )

    def test_precipitation_probability_negative_rejected(self):
        """강수확률은 음수가 될 수 없으므로 -5를 넣으면 실패해야 한다."""
        with pytest.raises(ValidationError):
            WeatherRecord(
                time="2026-07-20T00:00",
                temperature_2m=25.3,
                precipitation_probability=-5,
            )

    def test_temperature_out_of_realistic_range_rejected(self):
        """현실적으로 있을 수 없는 기온(999도)을 넣으면 실패해야 한다."""
        with pytest.raises(ValidationError):
            WeatherRecord(
                time="2026-07-20T00:00",
                temperature_2m=999,  # 현실적인 기온 범위(-90~60) 초과
                precipitation_probability=10,
            )


class TestCountryRecord:
    """CountryRecord의 alpha-3 코드 길이·인구수 범위 검증 규칙을 테스트한다."""

    def test_valid_record_passes(self):
        """정상 값이면 검증을 통과해야 한다."""
        record = CountryRecord(
            name="South Korea",
            cca3="KOR",
            capital="Seoul",
            region="Asia",
            subregion="Eastern Asia",
            population=51780579,
        )
        assert record.cca3 == "KOR"

    def test_cca3_wrong_length_rejected(self):
        """cca3는 alpha-3 코드(정확히 3글자)여야 하므로 2글자를 넣으면 실패해야 한다."""
        with pytest.raises(ValidationError):
            CountryRecord(
                name="South Korea",
                cca3="KR",  # alpha-3가 아니라 2글자라 실패해야 함
                capital="Seoul",
                region="Asia",
                subregion="Eastern Asia",
                population=51780579,
            )

    def test_negative_population_rejected(self):
        """인구수는 0 이상이어야 하므로 음수를 넣으면 실패해야 한다."""
        with pytest.raises(ValidationError):
            CountryRecord(
                name="South Korea",
                cca3="KOR",
                capital="Seoul",
                region="Asia",
                subregion="Eastern Asia",
                population=-1,
            )


class TestIPRecord:
    """IPRecord의 위도·경도 범위 검증 규칙을 테스트한다."""

    def test_valid_record_passes(self):
        """정상 값이면 검증을 통과해야 한다."""
        record = IPRecord(
            query="8.8.8.8",
            country="United States",
            region_name="Virginia",
            city="Ashburn",
            lat=39.03,
            lon=-77.5,
            timezone="America/New_York",
        )
        assert record.query == "8.8.8.8"

    def test_latitude_out_of_range_rejected(self):
        """위도는 -90~90 범위여야 하므로 200을 넣으면 실패해야 한다."""
        with pytest.raises(ValidationError):
            IPRecord(
                query="8.8.8.8",
                country="United States",
                region_name="Virginia",
                city="Ashburn",
                lat=200,  # 위도 범위(-90~90) 초과
                lon=-77.5,
                timezone="America/New_York",
            )
