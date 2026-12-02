from datetime import date

import numpy as np
import pytest
from PIL import Image

from eoapp.analysis import burn_stats
from eoapp.imaging import bright_fraction, colorize_dnbr, is_mostly_blank, to_jpeg
from eoapp.models import IndexRaster


def raster(nbr, ndvi=None, px=20.0):
    nbr = np.array(nbr, dtype="float32")
    ndvi = np.array(ndvi if ndvi is not None else np.zeros_like(nbr), dtype="float32")
    return IndexRaster(nbr=nbr, ndvi=ndvi, pixel_size_m=px, window_start=date(2023, 1, 1), window_end=date(2023, 1, 2))


def test_burn_stats_known_values():
    # 2x2 pixels of 20 m = 0.04 ha each. dNBR = pre - post = [0.0, 0.2, 0.5, NaN]
    pre = raster([[0.6, 0.6], [0.6, 0.6]], ndvi=[[0.7, 0.7], [0.7, 0.7]])
    post = raster([[0.6, 0.4], [0.1, np.nan]], ndvi=[[0.7, 0.5], [0.2, np.nan]])
    s = burn_stats(pre, post)
    assert s.valid_fraction == pytest.approx(0.75)
    assert s.area_analysed_ha == pytest.approx(0.1, abs=0.01)     # 3 px * 0.04 ha
    assert s.burned_ha == pytest.approx(0.1, abs=0.05)            # 2 px >= 0.10 -> 0.08 ha, rounded
    assert s.class_ha["Low severity"] == pytest.approx(0.0, abs=0.05)
    assert s.mean_dnbr_burned == pytest.approx(0.35, abs=1e-3)
    assert s.mean_ndvi_pre_burned == pytest.approx(0.7, abs=1e-3)
    assert s.mean_ndvi_post_burned == pytest.approx(0.35, abs=1e-3)


def test_burn_stats_large_area_hectares():
    # 100x100 px at 20 m = 400 ha; left half burned (dNBR 0.5)
    pre = raster(np.full((100, 100), 0.6))
    post_nbr = np.full((100, 100), 0.6)
    post_nbr[:, :50] = 0.1
    s = burn_stats(pre, raster(post_nbr))
    assert s.area_analysed_ha == pytest.approx(400)
    assert s.burned_ha == pytest.approx(200)
    assert s.moderate_or_high_ha == pytest.approx(200)
    assert s.class_ha["Moderate-high severity"] == pytest.approx(200)


def test_shape_mismatch_raises():
    with pytest.raises(ValueError):
        burn_stats(raster([[0.1]]), raster([[0.1, 0.2]]))


def test_to_jpeg_shrinks():
    big = Image.new("RGB", (2000, 1000), (10, 120, 30))
    small = Image.open(__import__("io").BytesIO(to_jpeg(big, max_side=512)))
    assert max(small.size) == 512 and small.format == "JPEG"


def test_colorize_and_blank_detection():
    img = colorize_dnbr(np.array([[0.0, 0.8], [np.nan, 0.3]]))
    px = np.asarray(img)
    assert tuple(px[0, 0]) == (10, 224, 66)      # unburned = green
    assert tuple(px[0, 1]) == (164, 31, 214)     # high severity = purple
    assert tuple(px[1, 0]) == (60, 60, 60)       # masked = grey
    assert is_mostly_blank(Image.new("RGB", (10, 10), (0, 0, 0)))
    assert not is_mostly_blank(Image.new("RGB", (10, 10), (100, 100, 100)))
    assert bright_fraction(Image.new("RGB", (10, 10), (240, 250, 250))) == 1.0
