"""Typed data containers shared by fetchers, analysis, the AI layer and the UI.

Every fetcher returns one of these dataclasses instead of raw JSON, so the rest of the
app never needs to know how a particular API formats its responses.
"""
from __future__ import annotations

import math
from dataclasses import dataclass, field
from datetime import date

import numpy as np


class DataUnavailable(Exception):
    """Raised by a fetcher when the source answered but has no usable data
    (empty search, fully clouded scene, dates outside the archive...).
    The message is shown to the user and passed to the AI, so keep it plain English."""


@dataclass(frozen=True)
class BBox:
    """Bounding box in WGS84 degrees.

    ONE convention everywhere in this app: (min_lon, min_lat, max_lon, max_lat),
    i.e. x before y, which is also what STAC, Sentinel Hub (CRS84) and WMS 1.1.1 expect.
    """
    min_lon: float
    min_lat: float
    max_lon: float
    max_lat: float

    def __post_init__(self) -> None:
        if not (-180 <= self.min_lon < self.max_lon <= 180):
            raise ValueError(f"Invalid longitudes: {self.min_lon}, {self.max_lon}")
        if not (-90 <= self.min_lat < self.max_lat <= 90):
            raise ValueError(f"Invalid latitudes: {self.min_lat}, {self.max_lat}")

    @property
    def center(self) -> tuple[float, float]:
        """(lat, lon) of the centre - note lat first, as humans usually write it."""
        return ((self.min_lat + self.max_lat) / 2, (self.min_lon + self.max_lon) / 2)

    @property
    def height_km(self) -> float:
        return (self.max_lat - self.min_lat) * 111.32

    @property
    def width_km(self) -> float:
        # A degree of longitude shrinks with latitude (cos(lat)).
        return (self.max_lon - self.min_lon) * 111.32 * math.cos(math.radians(self.center[0]))

    def as_list(self) -> list[float]:
        return [self.min_lon, self.min_lat, self.max_lon, self.max_lat]

    def __str__(self) -> str:
        return (f"lon {self.min_lon:.4f}..{self.max_lon:.4f}, lat {self.min_lat:.4f}..{self.max_lat:.4f} "
                f"(~{self.width_km:.1f} x {self.height_km:.1f} km)")


@dataclass(frozen=True)
class Place:
    name: str
    lat: float
    lon: float
    country: str = ""
    admin1: str = ""

    @property
    def label(self) -> str:
        return ", ".join(p for p in (self.name, self.admin1, self.country) if p)


@dataclass(frozen=True)
class DateWindows:
    """Dates derived from the fire period the user entered."""
    fire_start: date
    fire_end: date
    pre_start: date
    pre_end: date
    post_start: date
    post_end: date


@dataclass
class WeatherSummary:
    """Daily weather around the fire (Open-Meteo archive, ERA5-based reanalysis)."""
    lat: float
    lon: float
    start: date
    end: date
    daily: dict[str, list]          # variable name -> values, plus "time"
    units: dict[str, str]
    stats: dict[str, float | int | None]  # pre-computed numbers for the prompt
    source_url: str


@dataclass
class EoImage:
    """A small image ready for display and for the AI (already resized/compressed)."""
    title: str
    jpeg: bytes
    source: str          # e.g. "NASA GIBS - VIIRS_NOAA20_CorrectedReflectance_TrueColor"
    acquired: str        # date or date range shown to the user
    note: str = ""       # how to read the image (legend), sent to the AI too


@dataclass
class Scene:
    """One Sentinel-2 L2A product found via STAC."""
    id: str
    datetime: str
    cloud_cover: float
    tile: str


@dataclass
class SceneSearch:
    window_start: date
    window_end: date
    scenes: list[Scene]

    @property
    def best(self) -> Scene | None:
        return min(self.scenes, key=lambda s: s.cloud_cover) if self.scenes else None


@dataclass
class IndexRaster:
    """NBR and NDVI for a bbox and time window, from Sentinel Hub. NaN = masked (cloud, water, no data)."""
    nbr: np.ndarray
    ndvi: np.ndarray
    pixel_size_m: float
    window_start: date
    window_end: date

    @property
    def valid_fraction(self) -> float:
        return float(np.isfinite(self.nbr).mean()) if self.nbr.size else 0.0


@dataclass
class BurnStats:
    """Numbers computed by our code (not by the AI) from dNBR = NBR_pre - NBR_post."""
    valid_fraction: float
    pixel_size_m: float
    area_analysed_ha: float
    burned_ha: float                 # dNBR >= 0.10 (low severity or worse)
    moderate_or_high_ha: float       # dNBR >= 0.27
    class_ha: dict[str, float]       # USGS severity class -> hectares
    mean_dnbr_burned: float | None
    mean_ndvi_pre_burned: float | None
    mean_ndvi_post_burned: float | None


@dataclass
class SourceResult:
    """Outcome of one data source, for the 'sources used' panel and the prompt."""
    name: str
    ok: bool
    detail: str


@dataclass
class AnalysisBundle:
    """Everything fetched for one place + fire period. This is what the AI sees."""
    place_label: str
    bbox: BBox
    windows: DateWindows
    weather: WeatherSummary | None = None
    pre_scenes: SceneSearch | None = None
    post_scenes: SceneSearch | None = None
    burn: BurnStats | None = None
    images: list[EoImage] = field(default_factory=list)
    sources: list[SourceResult] = field(default_factory=list)
