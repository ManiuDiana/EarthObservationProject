from datetime import date

import pytest
from PIL import Image

from eoapp.ai import client
from eoapp.ai.prompts import MAX_IMAGES, SYSTEM_PROMPT, build_context, build_messages, estimate_input_tokens
from eoapp.config import MissingConfig, get_openai_key
from eoapp.geo import bbox_from_point, date_windows
from eoapp.imaging import to_jpeg
from eoapp.models import AnalysisBundle, BurnStats, EoImage, SourceResult


def make_bundle(n_images=4):
    img = to_jpeg(Image.new("RGB", (64, 64), (0, 128, 0)))
    b = AnalysisBundle(place_label="Test place", bbox=bbox_from_point(41, 26, 10),
                       windows=date_windows(date(2023, 8, 19), date(2023, 9, 3), today=date(2024, 1, 1)))
    b.images = [EoImage(f"img{i}", img, "src", "2023-08-26", "note") for i in range(n_images)]
    b.sources = [SourceResult("NASA GIBS", True, "ok"), SourceResult("Sentinel Hub (CDSE)", False, "Skipped: no creds")]
    b.burn = BurnStats(0.93, 40.0, 150000.0, 81234.5, 40000.0, {"High severity": 1000.0}, 0.45, 0.62, 0.21)
    return b


def test_context_contains_computed_numbers_and_failures():
    text = build_context(make_bundle())
    assert "81234.5 ha" in text
    assert "FAILED/SKIPPED" in text and "Skipped: no creds" in text
    assert "pre 0.62 -> post 0.21" in text


def test_messages_limit_images_and_use_low_detail():
    msgs = build_messages(make_bundle(n_images=5), "How big is the burn?")
    assert msgs[0] == {"role": "system", "content": SYSTEM_PROMPT}
    parts = msgs[1]["content"]
    images = [p for p in parts if p["type"] == "image_url"]
    assert len(images) == MAX_IMAGES
    assert all(p["image_url"]["detail"] == "low" for p in images)
    assert all(p["image_url"]["url"].startswith("data:image/jpeg;base64,") for p in images)
    assert parts[0]["text"].endswith("QUESTION: How big is the burn?")
    assert estimate_input_tokens(msgs) > 3 * 2833


def test_history_is_trimmed_to_last_two():
    hist = [("q1", "a1"), ("q2", "a2"), ("q3", "a3")]
    text = build_messages(make_bundle(), "q4", hist)[1]["content"][0]["text"]
    assert "q1" not in text and "q2" in text and "q3" in text


def test_missing_key_gives_friendly_errors(monkeypatch):
    monkeypatch.setenv("OPENAI_API_KEY", "")
    with pytest.raises(MissingConfig, match=r"\.env"):
        get_openai_key()
    with pytest.raises(client.AiError, match="OPENAI_API_KEY"):
        client.ask([{"role": "user", "content": "hi"}])


def test_cost_estimate():
    a = client.AiAnswer("x", "gpt-4o-mini", 1_000_000, 1_000_000)
    assert a.cost_usd == pytest.approx(0.75)
