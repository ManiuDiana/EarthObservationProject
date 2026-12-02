"""Place search, bounding boxes and date windows."""
from __future__ import annotations

import math
from datetime import date, timedelta

import requests

from .config import HTTP_TIMEOUT, USER_AGENT
from .models import BBox, DateWindows, Place

GEOCODING_URL = "https://geocoding-api.open-meteo.com/v1/search"

MIN_SIZE_KM = 2
MAX_SIZE_KM = 50      # keeps Sentinel Hub requests small (quota) and images meaningful


def geocode(name: str, count: int = 5) -> list[Place]:
    """Turn a place name into candidate coordinates (Open-Meteo Geocoding API, no key)."""
    name = name.strip()
    if len(name) < 2:
        return []
    r = requests.get(GEOCODING_URL, params={"name": name, "count": count, "language": "en", "format": "json"},
                     headers={"User-Agent": USER_AGENT}, timeout=HTTP_TIMEOUT)
    r.raise_for_status()
    return [Place(name=p["name"], lat=p["latitude"], lon=p["longitude"],
                  country=p.get("country", ""), admin1=p.get("admin1", ""))
            for p in r.json().get("results", [])]


def bbox_from_point(lat: float, lon: float, size_km: float) -> BBox:
    """Square box of size_km x size_km centred on (lat, lon).

    Converts km to degrees: 1 deg latitude ~ 111.32 km everywhere, 1 deg longitude
    ~ 111.32 * cos(lat) km (it shrinks towards the poles).
    """
    if not (-85 <= lat <= 85):
        raise ValueError("Latitude must be between -85 and 85 for this app.")
    if not (-180 <= lon <= 180):
        raise ValueError("Longitude must be between -180 and 180.")
    size_km = min(max(size_km, MIN_SIZE_KM), MAX_SIZE_KM)
    half_lat = (size_km / 2) / 111.32
    half_lon = (size_km / 2) / (111.32 * math.cos(math.radians(lat)))
    return BBox(min_lon=max(lon - half_lon, -180), min_lat=lat - half_lat,
                max_lon=min(lon + half_lon, 180), max_lat=lat + half_lat)


def date_windows(fire_start: date, fire_end: date, days: int = 30, today: date | None = None) -> DateWindows:
    """Derive the pre-fire and post-fire search windows from the fire period.

    pre-fire  = the `days` days before the fire started (vegetation before burning)
    post-fire = from the fire end to `days` days later (scar visible, smoke gone)
    """
    today = today or date.today()
    if fire_end < fire_start:
        raise ValueError("The fire end date must be on or after the start date.")
    if fire_start > today:
        raise ValueError("The fire start date is in the future.")
    post_end = min(fire_end + timedelta(days=days), today)
    return DateWindows(
        fire_start=fire_start,
        fire_end=fire_end,
        pre_start=fire_start - timedelta(days=days),
        pre_end=fire_start - timedelta(days=1),
        post_start=min(fire_end, today),
        post_end=post_end,
    )


def output_size(bbox: BBox, max_px: int) -> tuple[int, int]:
    """Pixel width/height that keeps the bbox aspect ratio with the longer side = max_px."""
    w_km, h_km = bbox.width_km, bbox.height_km
    if w_km >= h_km:
        return max_px, max(1, round(max_px * h_km / w_km))
    return max(1, round(max_px * w_km / h_km)), max_px
