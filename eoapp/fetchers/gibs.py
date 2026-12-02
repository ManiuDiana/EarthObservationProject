"""NASA GIBS (Global Imagery Browse Services) via WMS. No account needed.

Docs: https://nasa-gibs.github.io/gibs-api-docs/access-basics/
We use WMS 1.1.1 because its EPSG:4326 BBOX order is lon,lat (same as our BBox).
WMS 1.3.0 flips EPSG:4326 to lat,lon, a classic source of "the map is in the ocean" bugs.
Layer identifiers below were checked against the live GetCapabilities document.
"""
from __future__ import annotations

import logging
import re
import time
from datetime import date, timedelta

from ..geo import output_size
from ..imaging import bright_fraction, bytes_to_image, is_mostly_blank, to_jpeg
from ..models import BBox, DataUnavailable, EoImage
from ._http import request

log = logging.getLogger(__name__)
WMS_URL = "https://gibs.earthdata.nasa.gov/wms/epsg4326/best/wms.cgi"
SOURCE = "NASA GIBS"
IMG_PX = 512

# VIIRS (375-750 m) is preferred over MODIS: Terra/Aqua are near end of life.
# NOAA-20 data starts in 2018; SNPP covers earlier years. We try them in this order.
SATELLITES = ["NOAA20", "SNPP"]

TRUE_COLOR = "VIIRS_{sat}_CorrectedReflectance_TrueColor"
# Bands M11-I2-I1: burn scars look dark red/brown, vegetation green, active fire bright orange.
FIRE_FALSE_COLOR = "VIIRS_{sat}_CorrectedReflectance_BandsM11-I2-I1"
FIRES = "VIIRS_{sat}_Thermal_Anomalies_375m_All"


def _get_map(layers: list[str], bbox: BBox, day: date) -> bytes:
    w, h = output_size(bbox, IMG_PX)
    params = {
        "SERVICE": "WMS", "VERSION": "1.1.1", "REQUEST": "GetMap",
        "LAYERS": ",".join(layers),     # several layers are drawn on top of each other
        "STYLES": "", "SRS": "EPSG:4326",
        "BBOX": ",".join(f"{v:.5f}" for v in bbox.as_list()),
        "WIDTH": w, "HEIGHT": h, "FORMAT": "image/png", "TRANSPARENT": "FALSE",
        "TIME": day.isoformat(),
    }
    for attempt in (1, 2):
        r = request("GET", WMS_URL, SOURCE, params=params)
        if r.headers.get("Content-Type", "").startswith("image/"):
            return r.content
        # GIBS answers errors as XML with HTTP 200. In testing these were transient
        # (the identical request succeeded seconds later), so retry once.
        if attempt == 1:
            time.sleep(1)
    msg = re.search(r"<ServiceException[^>]*>(.*?)</ServiceException>", r.text, re.S)
    raise DataUnavailable(f"GIBS error for {day}: {(msg.group(1) if msg else r.text)[:200].strip()}")


def _try_days(layers: list[str], bbox: BBox, days: list[date]):
    """Yield (day, png) for each day that returns an image; skip days that error."""
    for day in days:
        try:
            yield day, _get_map(layers, bbox, day)
        except DataUnavailable as e:
            log.warning("%s", e)


def _first_good(layer_tpl: list[str], bbox: BBox, days: list[date]) -> tuple[bytes, str, date]:
    """Try satellites x nearby days until an image is not mostly blank (swath gaps / no data)."""
    for sat in SATELLITES:
        layers = [t.format(sat=sat) for t in layer_tpl]
        for day, png in _try_days(layers, bbox, days):
            if not is_mostly_blank(bytes_to_image(png)):
                return png, " + ".join(layers), day
    raise DataUnavailable(f"GIBS had no usable true-colour imagery near {days[0]}.")


def _least_cloudy(layer_tpl: list[str], bbox: BBox, days: list[date],
                  good_enough: float = 0.05) -> tuple[bytes, str, date, float]:
    """Try several days and keep the image with the fewest bright (cloud-like) pixels.
    Stops early once an image is nearly cloud-free, to save requests."""
    best: tuple[bytes, str, date, float] | None = None
    for sat in SATELLITES:
        layers = [t.format(sat=sat) for t in layer_tpl]
        for day, png in _try_days(layers, bbox, days):
            img = bytes_to_image(png)
            if is_mostly_blank(img):
                continue
            cloud = bright_fraction(img)
            if best is None or cloud < best[3]:
                best = (png, " + ".join(layers), day, cloud)
            if cloud <= good_enough:
                return best
        if best:  # this satellite had data; don't also query the older one
            return best
    raise DataUnavailable(f"GIBS had no usable false-colour imagery between {days[0]} and {days[-1]}.")


def _nearby(day: date) -> list[date]:
    return [day, day + timedelta(days=1), day - timedelta(days=1), day + timedelta(days=2)]


def fetch_gibs_images(bbox: BBox, fire_start: date, fire_end: date) -> tuple[list[EoImage], list[str]]:
    """Two daily, coarse context images:
    1. during the fire: true colour + VIIRS active-fire detections (red dots)
    2. after the fire: false colour M11-I2-I1 where the burn scar stands out
    Returns (images, errors) so a partial failure is still reported.
    """
    images: list[EoImage] = []
    errors: list[str] = []

    during = fire_start + (fire_end - fire_start) / 2
    try:
        png, layers, day = _first_good([TRUE_COLOR, FIRES], bbox, _nearby(during))
        images.append(EoImage(
            title=f"During the fire ({day}) - true colour + active fires",
            jpeg=to_jpeg(bytes_to_image(png)),
            source=f"NASA GIBS - {layers}", acquired=day.isoformat(),
            note="VIIRS ~375-750 m true colour; red/orange dots are VIIRS 375 m thermal anomalies "
                 "(active fire detections) for that day. White/grey plumes may be smoke or cloud."))
    except DataUnavailable as e:
        errors.append(str(e))

    # Search up to ~2 weeks after the fire (every 2nd day) for the clearest view of the scar.
    after_days = [fire_end + timedelta(days=d) for d in range(1, 16, 2)]
    after_days = [d for d in after_days if d < date.today()]
    try:
        if not after_days:
            raise DataUnavailable("The fire ended too recently for post-fire imagery.")
        png, layers, day, cloud = _least_cloudy([FIRE_FALSE_COLOR], bbox, after_days)
        images.append(EoImage(
            title=f"After the fire ({day}) - false colour M11-I2-I1",
            jpeg=to_jpeg(bytes_to_image(png)),
            source=f"NASA GIBS - {layers}", acquired=day.isoformat(),
            note="VIIRS bands M11-I2-I1 false colour (~375 m): healthy vegetation is green, "
                 "burn scars are dark red/brown, clouds are cyan/white. "
                 f"Clearest of {len(after_days)} dates tried; ~{cloud:.0%} of pixels look cloud-bright."))
    except DataUnavailable as e:
        errors.append(str(e))

    if not images:
        raise DataUnavailable(" ".join(errors))
    return images, errors
