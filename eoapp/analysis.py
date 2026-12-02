"""Burn severity from pre/post NBR. All numbers the AI reports come from here, not from the AI."""
from __future__ import annotations

import numpy as np

from .imaging import SEVERITY_CLASSES
from .models import BurnStats, IndexRaster

BURNED_THRESHOLD = 0.10      # USGS: dNBR >= 0.10 = at least low severity
MODERATE_THRESHOLD = 0.27    # USGS: dNBR >= 0.27 = moderate-low severity or worse


def dnbr(pre: IndexRaster, post: IndexRaster) -> np.ndarray:
    """dNBR = NBR_pre - NBR_post. Positive = vegetation lost to fire. NaN where either is masked."""
    if pre.nbr.shape != post.nbr.shape:
        raise ValueError(f"Pre/post shapes differ: {pre.nbr.shape} vs {post.nbr.shape}")
    return pre.nbr - post.nbr   # NaN propagates automatically


def burn_stats(pre: IndexRaster, post: IndexRaster) -> BurnStats:
    d = dnbr(pre, post)
    valid = np.isfinite(d)
    pixel_ha = (post.pixel_size_m ** 2) / 10_000
    burned = valid & (d >= BURNED_THRESHOLD)

    def mean_where(arr: np.ndarray, mask: np.ndarray) -> float | None:
        sel = arr[mask & np.isfinite(arr)]
        return round(float(sel.mean()), 3) if sel.size else None

    return BurnStats(
        valid_fraction=round(float(valid.mean()), 3),
        pixel_size_m=round(post.pixel_size_m, 1),
        area_analysed_ha=round(float(valid.sum()) * pixel_ha, 1),
        burned_ha=round(float(burned.sum()) * pixel_ha, 1),
        moderate_or_high_ha=round(float((valid & (d >= MODERATE_THRESHOLD)).sum()) * pixel_ha, 1),
        class_ha={label: round(float((valid & (d >= lo) & (d < hi)).sum()) * pixel_ha, 1)
                  for label, lo, hi, _ in SEVERITY_CLASSES},
        mean_dnbr_burned=mean_where(d, burned),
        mean_ndvi_pre_burned=mean_where(pre.ndvi, burned),
        mean_ndvi_post_burned=mean_where(post.ndvi, burned),
    )
