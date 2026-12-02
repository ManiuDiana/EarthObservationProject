"""Run all fetchers for one place + fire period and collect results.

Each source is independent: if one fails (cloudy, down, no account) the others still
run, and the failure is recorded so the UI and the AI can say what is missing.
"""
from __future__ import annotations

import logging
from datetime import date

from . import analysis
from .config import get_cdse_credentials
from .fetchers import gibs, openmeteo, sentinelhub, stac
from .geo import date_windows
from .imaging import colorize_dnbr, to_jpeg
from .models import AnalysisBundle, BBox, DataUnavailable, EoImage, SourceResult

log = logging.getLogger(__name__)


def run_analysis(place_label: str, bbox: BBox, fire_start: date, fire_end: date,
                 max_cloud: int = 30) -> AnalysisBundle:
    windows = date_windows(fire_start, fire_end)
    b = AnalysisBundle(place_label=place_label, bbox=bbox, windows=windows)

    # 1) Weather (Open-Meteo)
    try:
        b.weather = openmeteo.fetch_weather(bbox, fire_start, fire_end)
        b.sources.append(SourceResult(openmeteo.SOURCE, True,
                                      f"Daily weather {b.weather.start} to {b.weather.end} at bbox centre (ERA5-based)"))
    except DataUnavailable as e:
        b.sources.append(SourceResult(openmeteo.SOURCE, False, str(e)))

    # 2) Context imagery (NASA GIBS)
    try:
        imgs, errs = gibs.fetch_gibs_images(bbox, fire_start, fire_end)
        b.images.extend(imgs)
        b.sources.append(SourceResult(gibs.SOURCE, True, f"{len(imgs)} VIIRS image(s): " +
                                      "; ".join(i.acquired for i in imgs)))
        for err in errs:
            b.sources.append(SourceResult(gibs.SOURCE, False, err))
    except DataUnavailable as e:
        b.sources.append(SourceResult(gibs.SOURCE, False, str(e)))

    # 3) Sentinel-2 scene search (STAC): which dates are usable, and how cloudy?
    for label, start, end in (("pre", windows.pre_start, windows.pre_end),
                              ("post", windows.post_start, windows.post_end)):
        try:
            found = stac.search_scenes(bbox, start, end, max_cloud=max_cloud)
            setattr(b, f"{label}_scenes", found)
            best = found.best
            b.sources.append(SourceResult(stac.SOURCE, True,
                                          f"{label}-fire: {len(found.scenes)} scene(s) < {max_cloud}% cloud; "
                                          f"clearest {best.datetime[:10]} ({best.cloud_cover:.1f}%)"))
        except DataUnavailable as e:
            b.sources.append(SourceResult(stac.SOURCE, False, f"{label}-fire: {e}"))

    # 4) Burn severity (Sentinel Hub + our own dNBR maths). Needs a CDSE account.
    creds = get_cdse_credentials()
    if creds is None:
        b.sources.append(SourceResult(sentinelhub.SOURCE, False,
                                      "Skipped: CDSE_CLIENT_ID / CDSE_CLIENT_SECRET not set in .env"))
    elif b.pre_scenes is None or b.post_scenes is None:
        b.sources.append(SourceResult(sentinelhub.SOURCE, False,
                                      "Skipped: no usable pre- or post-fire Sentinel-2 scenes"))
    else:
        try:
            pre = sentinelhub.fetch_indices(bbox, windows.pre_start, windows.pre_end, creds, max_cloud)
            post = sentinelhub.fetch_indices(bbox, windows.post_start, windows.post_end, creds, max_cloud)
            b.burn = analysis.burn_stats(pre, post)
            b.images.append(EoImage(
                title="Burn severity (Sentinel-2 dNBR)",
                jpeg=to_jpeg(colorize_dnbr(analysis.dnbr(pre, post))),
                source="Copernicus Sentinel-2 L2A via Sentinel Hub; dNBR computed by this app",
                acquired=f"pre {windows.pre_start}..{windows.pre_end} vs post {windows.post_start}..{windows.post_end}",
                note="USGS dNBR classes: green = unburned, yellow = low, orange = moderate, "
                     "red-orange = moderate-high, purple = high severity; dark grey = masked (cloud/water/no data)."))
            b.sources.append(SourceResult(sentinelhub.SOURCE, True,
                                          f"NBR/NDVI mosaics at ~{b.burn.pixel_size_m:.0f} m; "
                                          f"{b.burn.valid_fraction:.0%} of pixels valid in both"))
        except DataUnavailable as e:
            b.sources.append(SourceResult(sentinelhub.SOURCE, False, str(e)))

    return b
