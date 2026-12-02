"""Open-Meteo Historical Weather API (ERA5-based reanalysis). No account needed.

Docs: https://open-meteo.com/en/docs/historical-weather-api
Free use is non-commercial, < 10,000 calls/day (https://open-meteo.com/en/terms).
"""
from __future__ import annotations

from datetime import date, timedelta

from ..models import BBox, DataUnavailable, WeatherSummary
from ._http import request

ARCHIVE_URL = "https://archive-api.open-meteo.com/v1/archive"
SOURCE = "Open-Meteo archive"

# Daily variables (names verified with a live request).
DAILY_VARS = [
    "temperature_2m_max",
    "relative_humidity_2m_min",
    "wind_speed_10m_max",
    "wind_gusts_10m_max",
    "precipitation_sum",
    "vapour_pressure_deficit_max",   # high VPD = very dry air = vegetation dries out
]
ARCHIVE_DELAY_DAYS = 5   # ERA5 arrives "daily with 5 days delay" per the docs
CONTEXT_DAYS = 14        # weather this many days before/after the fire


def fetch_weather(bbox: BBox, fire_start: date, fire_end: date, today: date | None = None) -> WeatherSummary:
    """Daily weather at the bbox centre from 14 days before the fire to 14 days after."""
    today = today or date.today()
    lat, lon = bbox.center
    start = fire_start - timedelta(days=CONTEXT_DAYS)
    end = min(fire_end + timedelta(days=CONTEXT_DAYS), today - timedelta(days=ARCHIVE_DELAY_DAYS))
    if end < start:
        raise DataUnavailable("The fire is too recent for the weather archive (it lags about 5 days).")

    params = {
        "latitude": round(lat, 4), "longitude": round(lon, 4),
        "start_date": start.isoformat(), "end_date": end.isoformat(),
        "daily": ",".join(DAILY_VARS), "timezone": "auto",
    }
    r = request("GET", ARCHIVE_URL, SOURCE, params=params)
    data = r.json()
    daily = data.get("daily") or {}
    if not daily.get("time"):
        raise DataUnavailable("Open-Meteo returned no daily weather for this place and period.")

    return WeatherSummary(
        lat=lat, lon=lon, start=start, end=end,
        daily=daily, units=data.get("daily_units", {}),
        stats=summarize(daily, fire_start, fire_end),
        source_url=r.url,
    )


def _vals(daily: dict, var: str, keep) -> list[float]:
    return [v for t, v in zip(daily["time"], daily.get(var, [])) if keep(t) and v is not None]


def summarize(daily: dict, fire_start: date, fire_end: date) -> dict:
    """Pre-compute the few numbers the AI needs, so it never has to do arithmetic on raw lists."""
    fs, fe = fire_start.isoformat(), fire_end.isoformat()
    before = lambda t: t < fs
    during = lambda t: fs <= t <= fe
    after = lambda t: t > fe

    def stat(fn, var, keep):
        v = _vals(daily, var, keep)
        return round(fn(v), 1) if v else None

    # Longest run of days with < 1 mm rain before the fire (dry spell that primes fuels).
    run = best = 0
    for t, p in zip(daily["time"], daily.get("precipitation_sum", [])):
        if t >= fs:
            break
        run = run + 1 if (p is not None and p < 1.0) else 0
        best = max(best, run)

    return {
        "max_temp_during_C": stat(max, "temperature_2m_max", during),
        "mean_max_temp_before_C": stat(lambda v: sum(v) / len(v), "temperature_2m_max", before),
        "min_humidity_during_pct": stat(min, "relative_humidity_2m_min", during),
        "max_wind_during_kmh": stat(max, "wind_speed_10m_max", during),
        "max_gust_during_kmh": stat(max, "wind_gusts_10m_max", during),
        "max_vpd_during_kPa": stat(max, "vapour_pressure_deficit_max", during),
        "rain_before_mm": stat(sum, "precipitation_sum", before),
        "rain_during_mm": stat(sum, "precipitation_sum", during),
        "rain_after_mm": stat(sum, "precipitation_sum", after),
        "dry_days_before_fire": best,
    }
