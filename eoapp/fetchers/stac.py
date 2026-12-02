"""Copernicus Data Space STAC API: search Sentinel-2 L2A scenes. No account needed.

Docs: https://documentation.dataspace.copernicus.eu/APIs/STAC.html
STAC gives metadata (dates, cloud cover, tile) plus links to full 110 km products.
We only use it to *find* scenes and report cloud cover; the pixels come from Sentinel Hub,
which cuts out just our bbox (no multi-hundred-MB downloads).
"""
from __future__ import annotations

from datetime import date

from ..models import BBox, DataUnavailable, Scene, SceneSearch
from ._http import request

SEARCH_URL = "https://stac.dataspace.copernicus.eu/v1/search"
COLLECTION = "sentinel-2-l2a"
SOURCE = "Copernicus STAC"


def search_scenes(bbox: BBox, start: date, end: date, max_cloud: float = 30, limit: int = 50) -> SceneSearch:
    body = {
        "collections": [COLLECTION],
        "bbox": bbox.as_list(),
        "datetime": f"{start.isoformat()}T00:00:00Z/{end.isoformat()}T23:59:59Z",
        "query": {"eo:cloud_cover": {"lt": max_cloud}},
        "sortby": [{"field": "properties.eo:cloud_cover", "direction": "asc"}],
        "limit": limit,
    }
    r = request("POST", SEARCH_URL, SOURCE, json=body)
    scenes = []
    for f in r.json().get("features", []):
        props = f.get("properties", {})
        # Product id looks like S2A_MSIL2A_20230912T090601_N0510_R050_T35TLF_...; the T-part is the MGRS tile.
        tile = next((p[1:] for p in f["id"].split("_") if p.startswith("T") and len(p) == 6), "")
        scenes.append(Scene(id=f["id"], datetime=props.get("datetime", ""),
                            cloud_cover=float(props.get("eo:cloud_cover", 100)), tile=tile))
    if not scenes:
        raise DataUnavailable(
            f"No Sentinel-2 scenes with < {max_cloud:.0f}% cloud between {start} and {end}. "
            "Try a longer date window.")
    return SceneSearch(window_start=start, window_end=end, scenes=scenes)
