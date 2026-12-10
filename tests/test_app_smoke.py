"""Load the Streamlit app headlessly (no network, no real key) and check the first screen."""
import pytest
import streamlit as st
from streamlit.testing.v1 import AppTest

from eoapp.ai import catalog
from eoapp.ai.catalog import ModelInfo


@pytest.fixture(autouse=True)
def isolated(monkeypatch):
    monkeypatch.setenv("OPENAI_API_KEY", "")
    monkeypatch.setenv("OPENAI_MODEL", "gpt-4o")
    st.cache_data.clear()


def load() -> AppTest:
    at = AppTest.from_file("../app.py", default_timeout=30).run()
    assert not at.exception
    return at


def test_app_first_screen_renders():
    at = load()
    assert at.title[0].value.startswith("🔥 Wildfire EO Explainer")
    assert any("Fetch satellite" in b.label for b in at.button)
    assert any("OPENAI_API_KEY missing" in w.value for w in at.warning)


def test_model_picker_defaults_to_env_and_keeps_choice(monkeypatch):
    monkeypatch.setenv("OPENAI_API_KEY", "test")
    monkeypatch.setattr(catalog, "fetch_models", lambda: [
        ModelInfo("gpt-4o", 1, "2099-01-14"), ModelInfo("gpt-6.2-sol", 2), ModelInfo("whisper-1", 3)])
    at = load()
    box = at.selectbox(key="model")
    assert box.value == "gpt-4o" and len(box.options) == 2
    assert any("retires this model on 2099-01-14" in c.value for c in at.caption)
    at = box.select("gpt-6.2-sol").run()
    assert at.selectbox(key="model").value == "gpt-6.2-sol"


def test_model_list_failure_keeps_app_usable(monkeypatch):
    monkeypatch.setenv("OPENAI_API_KEY", "test")

    def boom():
        raise ConnectionError("offline")
    monkeypatch.setattr(catalog, "fetch_models", boom)
    assert any("Could not load the model list" in w.value for w in load().warning)
