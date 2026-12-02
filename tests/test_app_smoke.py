"""Load the Streamlit app headlessly and check the first screen renders without errors."""
from streamlit.testing.v1 import AppTest


def test_app_first_screen_renders():
    at = AppTest.from_file("../app.py", default_timeout=30).run()
    assert not at.exception
    assert at.title[0].value.startswith("🔥 Wildfire EO Explainer")
    assert any("Fetch satellite" in b.label for b in at.button)
