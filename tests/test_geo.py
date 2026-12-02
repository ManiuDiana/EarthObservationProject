from datetime import date

import pytest

from eoapp.geo import bbox_from_point, date_windows, output_size
from eoapp.models import BBox


def test_bbox_is_lon_lat_ordered_and_right_size():
    b = bbox_from_point(lat=41.0, lon=26.0, size_km=20)
    assert b.min_lon < 26.0 < b.max_lon          # x = longitude
    assert b.min_lat < 41.0 < b.max_lat          # y = latitude
    assert b.width_km == pytest.approx(20, rel=0.01)
    assert b.height_km == pytest.approx(20, rel=0.01)
    assert b.as_list() == [b.min_lon, b.min_lat, b.max_lon, b.max_lat]


def test_bbox_size_is_clamped():
    assert bbox_from_point(0, 0, 500).width_km == pytest.approx(50, rel=0.01)
    assert bbox_from_point(0, 0, 0.1).width_km == pytest.approx(2, rel=0.01)


def test_invalid_coordinates_rejected():
    with pytest.raises(ValueError):
        bbox_from_point(95, 0, 10)
    with pytest.raises(ValueError):
        BBox(10, 0, 5, 1)  # min_lon > max_lon


def test_date_windows():
    w = date_windows(date(2023, 8, 19), date(2023, 9, 3), days=30, today=date(2024, 1, 1))
    assert w.pre_end == date(2023, 8, 18)
    assert w.pre_start == date(2023, 7, 20)
    assert w.post_start == date(2023, 9, 3)
    assert w.post_end == date(2023, 10, 3)


def test_date_windows_clips_to_today_and_validates():
    w = date_windows(date(2024, 1, 1), date(2024, 1, 5), today=date(2024, 1, 10))
    assert w.post_end == date(2024, 1, 10)
    with pytest.raises(ValueError):
        date_windows(date(2024, 1, 5), date(2024, 1, 1))


def test_output_size_keeps_aspect():
    b = BBox(0, 0, 2, 1)  # twice as wide as tall (near the equator)
    w, h = output_size(b, 512)
    assert w == 512 and h == pytest.approx(256, abs=2)
