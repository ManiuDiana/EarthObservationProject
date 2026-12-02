"""Fetcher logic tested without network: HTTP calls are replaced by fakes."""
import io
from datetime import date

import numpy as np
import pytest
import tifffile

from eoapp.fetchers import openmeteo, sentinelhub
from eoapp.geo import bbox_from_point
from eoapp.models import DataUnavailable


class FakeResponse:
    def __init__(self, json_data=None, content=b"", url="https://example"):
        self._json, self.content, self.url = json_data, content, url

    def json(self):
        return self._json


def test_weather_summary_numbers():
    daily = {
        "time": ["2023-08-17", "2023-08-18", "2023-08-19", "2023-08-20", "2023-08-21"],
        "temperature_2m_max": [30, 32, 35, 36, 28],
        "relative_humidity_2m_min": [40, 35, 20, 18, 50],
        "wind_speed_10m_max": [10, 20, 30, 40, 5],
        "wind_gusts_10m_max": [20, 40, 60, 70, 10],
        "precipitation_sum": [0, 0.2, 0, 0, 12],
        "vapour_pressure_deficit_max": [2, 3, 4, 5, 1],
    }
    s = openmeteo.summarize(daily, date(2023, 8, 19), date(2023, 8, 20))
    assert s["max_temp_during_C"] == 36
    assert s["min_humidity_during_pct"] == 18
    assert s["max_gust_during_kmh"] == 70
    assert s["rain_after_mm"] == 12
    assert s["dry_days_before_fire"] == 2
    assert s["mean_max_temp_before_C"] == 31


def test_weather_too_recent(monkeypatch):
    b = bbox_from_point(41, 26, 10)
    with pytest.raises(DataUnavailable):
        openmeteo.fetch_weather(b, date(2024, 1, 10), date(2024, 1, 10), today=date(2023, 12, 1))


def _tiff(nbr, ndvi):
    buf = io.BytesIO()
    tifffile.imwrite(buf, np.stack([nbr, ndvi], axis=-1).astype("float32"))
    return buf.getvalue()


def test_sentinelhub_parses_tiff(monkeypatch):
    nbr = np.full((10, 10), 0.5, dtype="float32")
    nbr[0, :] = np.nan   # 10% masked
    calls = []

    def fake_request(method, url, source, **kw):
        calls.append(url)
        if url == sentinelhub.TOKEN_URL:
            return FakeResponse({"access_token": "t", "expires_in": 600})
        assert kw["headers"]["Authorization"] == "Bearer t"
        assert kw["json"]["input"]["data"][0]["type"] == "sentinel-2-l2a"
        return FakeResponse(content=_tiff(nbr, nbr * 0 + 0.7))

    monkeypatch.setattr(sentinelhub, "request", fake_request)
    sentinelhub._token_cache.clear()
    r = sentinelhub.fetch_indices(bbox_from_point(41, 26, 10), date(2023, 7, 1), date(2023, 7, 30), ("id", "secret"))
    assert r.valid_fraction == pytest.approx(0.9)
    assert float(np.nanmean(r.ndvi)) == pytest.approx(0.7)
    # second call reuses the cached token
    sentinelhub.fetch_indices(bbox_from_point(41, 26, 10), date(2023, 7, 1), date(2023, 7, 30), ("id", "secret"))
    assert calls.count(sentinelhub.TOKEN_URL) == 1


def test_sentinelhub_all_clouds_raises(monkeypatch):
    nan = np.full((5, 5), np.nan, dtype="float32")
    monkeypatch.setattr(sentinelhub, "request", lambda *a, **k: FakeResponse(
        {"access_token": "t", "expires_in": 600}, content=_tiff(nan, nan)))
    sentinelhub._token_cache.clear()
    with pytest.raises(DataUnavailable, match="cloud"):
        sentinelhub.fetch_indices(bbox_from_point(41, 26, 10), date(2023, 7, 1), date(2023, 7, 30), ("id", "s"))
