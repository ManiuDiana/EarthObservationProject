"""Sentinel Hub Process API on Copernicus Data Space: NBR and NDVI for our bbox.

Needs a free CDSE account + OAuth client (CDSE_CLIENT_ID / CDSE_CLIENT_SECRET in .env).
Docs:  https://documentation.dataspace.copernicus.eu/APIs/SentinelHub/Process.html
Auth:  https://documentation.dataspace.copernicus.eu/APIs/SentinelHub/Overview/Authentication.html
Quota: 10,000 requests and 10,000 processing units per month, 300/minute
       (https://documentation.dataspace.copernicus.eu/Quotas.html).

The index maths happens server-side in an "evalscript" (small JavaScript run per pixel),
so we download only two float layers for a <= 1000 px box, not whole satellite products.
"""
from __future__ import annotations

import io
import time
from datetime import date

import numpy as np
import tifffile

from ..geo import output_size
from ..models import BBox, DataUnavailable, IndexRaster
from ._http import request

TOKEN_URL = "https://identity.dataspace.copernicus.eu/auth/realms/CDSE/protocol/openid-connect/token"
PROCESS_URL = "https://sh.dataspace.copernicus.eu/api/v1/process"
SOURCE = "Sentinel Hub (CDSE)"
MAX_PX = 1000            # output limit is 2500 px; 1000 keeps processing units low
TARGET_RES_M = 20        # B8A and B12 (the NBR bands) are native 20 m

# SCL = Scene Classification Layer produced by ESA's L2A processor. We mask:
#   0 no data, 1 saturated/defective, 3 cloud shadow, 6 water, 8/9 cloud, 10 cirrus, 11 snow.
# We KEEP 2 ("dark area pixels") because fresh burn scars are often classified as dark areas.
EVALSCRIPT = """
//VERSION=3
function setup() {
  return {
    input: [{ bands: ["B04", "B08", "B8A", "B12", "SCL", "dataMask"] }],
    output: { bands: 2, sampleType: "FLOAT32" }
  };
}
var MASKED = [0, 1, 3, 6, 8, 9, 10, 11];
function ratio(a, b) { return (a + b) === 0 ? NaN : (a - b) / (a + b); }
function evaluatePixel(s) {
  if (s.dataMask === 0 || MASKED.indexOf(s.SCL) !== -1) { return [NaN, NaN]; }
  return [ratio(s.B8A, s.B12),   // NBR  = (NIR - SWIR2) / (NIR + SWIR2)
          ratio(s.B08, s.B04)];  // NDVI = (NIR - Red)   / (NIR + Red)
}
"""

_token_cache: dict[str, tuple[str, float]] = {}


def get_token(client_id: str, client_secret: str) -> str:
    """OAuth2 client-credentials token, reused until shortly before it expires."""
    cached = _token_cache.get(client_id)
    if cached and cached[1] > time.time() + 30:
        return cached[0]
    r = request("POST", TOKEN_URL, "Copernicus login", data={
        "grant_type": "client_credentials", "client_id": client_id, "client_secret": client_secret})
    payload = r.json()
    token = payload["access_token"]
    _token_cache[client_id] = (token, time.time() + float(payload.get("expires_in", 300)))
    return token


def fetch_indices(bbox: BBox, start: date, end: date, credentials: tuple[str, str],
                  max_cloud: int = 30) -> IndexRaster:
    """Cloud-masked NBR and NDVI mosaic over [start, end] (least cloudy scenes first)."""
    # Resolution: native 20 m if the box is small, otherwise coarser so the side stays <= MAX_PX.
    longest_m = max(bbox.width_km, bbox.height_km) * 1000
    px = min(MAX_PX, max(16, round(longest_m / TARGET_RES_M)))
    w, h = output_size(bbox, px)

    body = {
        "input": {
            "bounds": {"bbox": bbox.as_list(),
                       "properties": {"crs": "http://www.opengis.net/def/crs/OGC/1.3/CRS84"}},
            "data": [{
                "type": "sentinel-2-l2a",
                "dataFilter": {
                    "timeRange": {"from": f"{start.isoformat()}T00:00:00Z", "to": f"{end.isoformat()}T23:59:59Z"},
                    "maxCloudCoverage": max_cloud,
                    "mosaickingOrder": "leastCC",
                },
                # harmonizeValues defaults to true: removes the 2022 processing-baseline offset,
                # so indices from before and after Jan 2022 are comparable.
            }],
        },
        "output": {"width": w, "height": h,
                   "responses": [{"identifier": "default", "format": {"type": "image/tiff"}}]},
        "evalscript": EVALSCRIPT,
    }
    token = get_token(*credentials)
    r = request("POST", PROCESS_URL, SOURCE, json=body,
                headers={"Authorization": f"Bearer {token}", "Accept": "image/tiff"})
    arr = tifffile.imread(io.BytesIO(r.content)).astype("float32")
    if arr.ndim != 3 or arr.shape[-1] != 2:
        raise DataUnavailable(f"Unexpected Sentinel Hub output shape {arr.shape}.")
    raster = IndexRaster(nbr=arr[..., 0], ndvi=arr[..., 1], pixel_size_m=longest_m / px,
                         window_start=start, window_end=end)
    if raster.valid_fraction < 0.05:
        raise DataUnavailable(
            f"Sentinel-2 between {start} and {end} is almost entirely cloud/no-data over this area "
            f"({raster.valid_fraction:.0%} valid pixels).")
    return raster
