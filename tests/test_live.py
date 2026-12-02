"""Real API calls on the Evros 2023 fire. Run with:  pytest -m live
Sentinel Hub tests are skipped unless CDSE credentials are in .env."""
from datetime import date

import pytest

from eoapp.config import get_cdse_credentials
from eoapp.events import EVENTS
from eoapp.fetchers import gibs, openmeteo, sentinelhub, stac
from eoapp.geo import bbox_from_point, geocode

pytestmark = pytest.mark.live
EV = EVENTS["evros"]
BBOX = bbox_from_point(EV.lat, EV.lon, EV.size_km)


def test_geocode():
    places = geocode("Alexandroupoli")
    assert places and places[0].country == "Greece"


def test_openmeteo_shows_fire_weather():
    w = openmeteo.fetch_weather(BBOX, EV.fire_start, EV.fire_end)
    assert w.stats["max_temp_during_C"] > 25
    assert w.stats["max_gust_during_kmh"] > 30


def test_gibs_returns_both_images():
    imgs, errors = gibs.fetch_gibs_images(BBOX, EV.fire_start, EV.fire_end)
    assert len(imgs) == 2, errors
    assert all(len(i.jpeg) > 5_000 for i in imgs)


def test_stac_finds_clear_scenes():
    s = stac.search_scenes(BBOX, date(2023, 9, 3), date(2023, 10, 3), max_cloud=20)
    assert s.best.cloud_cover < 5


@pytest.mark.skipif(get_cdse_credentials() is None, reason="CDSE credentials not configured")
def test_sentinelhub_burn_detected():
    from eoapp.analysis import burn_stats
    creds = get_cdse_credentials()
    pre = sentinelhub.fetch_indices(BBOX, date(2023, 7, 20), date(2023, 8, 18), creds)
    post = sentinelhub.fetch_indices(BBOX, date(2023, 9, 3), date(2023, 10, 3), creds)
    s = burn_stats(pre, post)
    assert s.burned_ha > 10_000   # tens of thousands of ha burned in this box
