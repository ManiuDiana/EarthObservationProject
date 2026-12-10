from datetime import date
from types import SimpleNamespace

import openai
import pytest
from PIL import Image

from eoapp.ai import client
from eoapp.ai.catalog import ModelInfo, select_usable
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
    assert estimate_input_tokens(msgs, "gpt-4o-mini") > 3 * 2833
    assert estimate_input_tokens(msgs, "gpt-4o") < 3 * 2833      # gpt-4o bills far fewer tokens per image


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
    assert client.AiAnswer("x", "gpt-4o-mini", 1_000_000, 1_000_000).cost_usd == pytest.approx(0.75)
    # a dated snapshot is priced like its base model, not like gpt-4o-mini
    assert client.AiAnswer("x", "gpt-4o-2024-08-06", 1_000_000, 1_000_000).cost_usd == pytest.approx(12.5)
    unknown = client.AiAnswer("x", "gpt-99", 10, 10)
    assert unknown.cost_usd is None and "cost unknown" in unknown.usage_label


def test_select_usable_filters_and_sorts():
    ids = ["gpt-4o", "gpt-4o-2024-08-06", "gpt-4o-mini-tts", "gpt-audio", "gpt-image-2", "gpt-5.4-pro", "o3",
           "gpt-5.3-codex", "gpt-5-search-api", "text-embedding-3-small", "whisper-1", "gpt-6.2-sol", "gpt-realtime"]
    models = [ModelInfo(i, created=n) for n, i in enumerate(ids)]
    assert [m.id for m in select_usable(models)] == ["gpt-6.2-sol", "o3", "gpt-4o"]   # newest first
    assert "gpt-4o-2024-08-06" in [m.id for m in select_usable(models, keep="gpt-4o-2024-08-06")]


def test_select_usable_hides_retired_models():
    models = [ModelInfo("gpt-5", shutdown="2026-12-11"), ModelInfo("gpt-4o", shutdown="2027-01-14")]
    assert [m.id for m in select_usable(models, today=date(2026, 12, 12))] == ["gpt-4o"]


class FakeBadRequest(openai.BadRequestError):
    def __init__(self, message):
        Exception.__init__(self, message)   # skip the real constructor, which needs an HTTP response


class FakeOpenAI:
    """Stands in for openai.OpenAI; rejects a custom temperature like the newer models do."""
    calls: list[dict] = []
    reply = "fine"

    def __init__(self, **_):
        self.chat = SimpleNamespace(completions=SimpleNamespace(create=self.create))

    def create(self, **kw):
        FakeOpenAI.calls.append(kw)
        if "temperature" in kw:
            raise FakeBadRequest("Unsupported value: 'temperature'")
        return SimpleNamespace(model=kw["model"], usage=SimpleNamespace(prompt_tokens=5, completion_tokens=7),
                               choices=[SimpleNamespace(message=SimpleNamespace(content=FakeOpenAI.reply))])


@pytest.fixture
def fake_openai(monkeypatch, tmp_path):
    monkeypatch.setenv("OPENAI_API_KEY", "test")
    monkeypatch.setattr(client.openai, "OpenAI", FakeOpenAI)
    monkeypatch.setattr(client, "USAGE_LOG", tmp_path / "usage.csv")
    monkeypatch.setattr(client, "_no_temperature", set())
    monkeypatch.setattr(FakeOpenAI, "calls", [])
    return FakeOpenAI


def test_ask_uses_chosen_model_and_adapts_to_temperature(fake_openai):
    assert client.ask([], "gpt-6.2-sol").text == "fine"
    client.ask([], "gpt-6.2-sol")
    assert ["temperature" in c for c in fake_openai.calls] == [True, False, False]   # remembered 2nd time
    assert {c["model"] for c in fake_openai.calls} == {"gpt-6.2-sol"}


def test_empty_answer_is_an_error(fake_openai, monkeypatch):
    monkeypatch.setattr(fake_openai, "reply", "")
    with pytest.raises(client.AiError, match="empty answer"):
        client.ask([], "gpt-6.2-sol")
