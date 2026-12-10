"""Wildfire EO Explainer - Streamlit UI.

Run:  .venv\\Scripts\\streamlit run app.py
The UI only collects input and displays results; all logic lives in the eoapp package.
"""
from __future__ import annotations

import logging
from datetime import date

import folium
import pandas as pd
import streamlit as st
from streamlit_folium import st_folium

from eoapp.ai.catalog import ModelInfo, fetch_models, price, select_usable
from eoapp.ai.client import AiError, ask
from eoapp.ai.prompts import build_context, build_messages, estimate_input_tokens
from eoapp.config import DEFAULT_MODEL, MissingConfig, get_cdse_credentials, get_model, get_openai_key
from eoapp.events import EVENTS
from eoapp.geo import MAX_SIZE_KM, MIN_SIZE_KM, bbox_from_point, geocode
from eoapp.models import AnalysisBundle
from eoapp.pipeline import run_analysis

logging.basicConfig(level=logging.INFO, format="%(levelname)s %(name)s: %(message)s")
st.set_page_config(page_title="Wildfire EO Explainer", page_icon="🔥", layout="wide")

EXAMPLE_QUESTIONS = [
    "How large is the burned area and how severe was the burn?",
    "What weather conditions helped the fire spread?",
    "How much did vegetation (NDVI) drop in the burned area?",
    "What are the main limitations of this data?",
]

# ---------- session state defaults (first run = Evros preset) ----------
ss = st.session_state
_default = EVENTS["evros"]
ss.setdefault("lat", _default.lat)
ss.setdefault("lon", _default.lon)
ss.setdefault("size_km", int(_default.size_km))
ss.setdefault("fire_start", _default.fire_start)
ss.setdefault("fire_end", _default.fire_end)
ss.setdefault("place_label", _default.label)
ss.setdefault("bundle", None)
ss.setdefault("qa", [])            # list of (question, answer, usage label)
ss.setdefault("question", "")

# A map click is stored as "pending" and applied here, BEFORE the lat/lon widgets are created
# (Streamlit does not allow changing a widget's value after it has been drawn in the same run).
if "pending_center" in ss:
    ss.lat, ss.lon = ss.pop("pending_center")
    ss.place_label = f"Map point {ss.lat:.4f}, {ss.lon:.4f}"


def apply_preset() -> None:
    ev = EVENTS.get(ss.preset)
    if ev:
        ss.lat, ss.lon, ss.size_km = ev.lat, ev.lon, int(ev.size_km)
        ss.fire_start, ss.fire_end, ss.place_label = ev.fire_start, ev.fire_end, ev.label


def apply_search_result() -> None:
    p = ss.search_choice
    if p is not None:
        ss.lat, ss.lon, ss.place_label = round(p.lat, 4), round(p.lon, 4), p.label


@st.cache_data(show_spinner=False, ttl=6 * 3600)
def cached_analysis(label: str, lat: float, lon: float, size_km: int,
                    fire_start: date, fire_end: date, max_cloud: int) -> AnalysisBundle:
    """Cached so asking several questions about the same place doesn't re-download data."""
    return run_analysis(label, bbox_from_point(lat, lon, size_km), fire_start, fire_end, max_cloud)


@st.cache_data(show_spinner=False, ttl=24 * 3600)
def cached_geocode(name: str):
    return geocode(name)


@st.cache_data(show_spinner="Loading your OpenAI models...", ttl=3600)
def cached_models() -> list[ModelInfo]:
    return fetch_models()


def model_picker() -> str:
    """Dropdown of the chat models this API key can use. Returns the chosen model id."""
    configured = get_model()
    try:
        get_openai_key()
        options = {m.id: m for m in select_usable(cached_models(), keep=configured)}
    except MissingConfig:
        st.warning("OPENAI_API_KEY missing: add it to .env (see README). Data can still be fetched.")
        return configured
    except Exception as e:  # bad key, no network... - keep the app usable
        logging.warning("Could not list OpenAI models: %s", e.__class__.__name__)
        st.warning(f"Could not load the model list ({e.__class__.__name__}). Using {configured}.")
        return configured
    if not options:
        st.warning(f"This API key lists no compatible chat models. Using {configured}.")
        return configured

    if ss.get("model") not in options:   # first run, or the model was retired meanwhile
        ss.model = next((m for m in (configured, DEFAULT_MODEL) if m in options), next(iter(options)))
    st.selectbox("OpenAI model", list(options), key="model", format_func=lambda i: options[i].label,
                 help="Chat models your API key can see, newest first. Prices are USD per 1M input / output "
                      "tokens. Models this app can't use (audio, image generation, -pro, codex, search) and "
                      "dated snapshots are hidden.")
    if configured not in options:
        st.caption(f"⚠️ {configured} (OPENAI_MODEL in .env) can't be used here.")
    if options[ss.model].shutdown:
        st.caption(f"⚠️ OpenAI retires this model on {options[ss.model].shutdown}.")
    return ss.model


# ---------- sidebar: inputs ----------
with st.sidebar:
    st.header("1. Place")
    st.selectbox("Known fire (preset)", ["(custom)"] + list(EVENTS), key="preset", on_change=apply_preset,
                 format_func=lambda k: EVENTS[k].label if k in EVENTS else k)
    query = st.text_input("Search a place", placeholder="e.g. Alexandroupolis")
    if query:
        try:
            results = cached_geocode(query)
        except Exception as e:  # network errors etc. - show, don't crash
            results = []
            st.error(f"Place search failed: {e}")
        if results:
            st.selectbox("Pick a result", [None] + results, key="search_choice", on_change=apply_search_result,
                         format_func=lambda p: "-" if p is None else f"{p.label} ({p.lat:.2f}, {p.lon:.2f})")
        elif query:
            st.caption("No match found.")
    c1, c2 = st.columns(2)
    c1.number_input("Latitude", -85.0, 85.0, key="lat", format="%.4f", step=0.01)
    c2.number_input("Longitude", -180.0, 180.0, key="lon", format="%.4f", step=0.01)
    st.slider("Area size (km)", MIN_SIZE_KM, MAX_SIZE_KM, key="size_km",
              help="Square box around the point. Bigger = coarser Sentinel-2 pixels (max 1000 px per side).")
    st.caption("Tip: click on the map to move the centre.")

    st.header("2. Fire dates")
    st.date_input("Fire start", key="fire_start", max_value=date.today())
    st.date_input("Fire end", key="fire_end", max_value=date.today())
    max_cloud = st.slider("Max scene cloud cover (%)", 5, 80, 30,
                          help="Sentinel-2 scenes cloudier than this are ignored.")
    fetch = st.button("Fetch satellite & weather data", type="primary", width="stretch")

    st.header("3. AI model")
    model = model_picker()

    st.divider()
    st.caption("Configuration")
    if get_cdse_credentials():
        st.caption("✅ Copernicus (Sentinel Hub) credentials found")
    else:
        st.info("No Copernicus credentials: burn-severity (dNBR) analysis will be skipped. See README.")

# ---------- main area ----------
st.title("🔥 Wildfire EO Explainer")
st.caption("Free satellite and weather data, explained by an AI model. Numbers are computed by the app; "
           "the AI only interprets them.")

try:
    bbox = bbox_from_point(ss.lat, ss.lon, ss.size_km)
except ValueError as e:
    st.error(str(e))
    st.stop()

# Map with the area of interest. Clicking sets a new centre.
m = folium.Map(location=[ss.lat, ss.lon], zoom_start=9, tiles="OpenStreetMap")
folium.Rectangle([[bbox.min_lat, bbox.min_lon], [bbox.max_lat, bbox.max_lon]],
                 color="#d9480f", weight=2, fill=True, fill_opacity=0.08).add_to(m)
map_out = st_folium(m, height=320, use_container_width=True, returned_objects=["last_clicked"], key="map")
click = (map_out or {}).get("last_clicked")
if click and (round(click["lat"], 4), round(click["lng"], 4)) != (round(ss.lat, 4), round(ss.lon, 4)):
    if ss.get("_last_click") != click:          # ignore the same click replayed on rerun
        ss._last_click = click
        ss.pending_center = (round(click["lat"], 4), round(click["lng"], 4))
        st.rerun()
st.caption(f"Area of interest: {bbox}")

if fetch:
    if ss.fire_end < ss.fire_start:
        st.error("Fire end date must be on or after the start date.")
    else:
        with st.spinner("Fetching NASA GIBS imagery, Sentinel-2 scenes and weather... (first run ~20-60 s)"):
            try:
                ss.bundle = cached_analysis(ss.place_label, ss.lat, ss.lon, ss.size_km,
                                            ss.fire_start, ss.fire_end, max_cloud)
                ss.qa = []
            except Exception as e:  # last-resort guard so the UI never shows a raw traceback
                logging.exception("Analysis failed")
                st.error(f"Data fetching failed unexpectedly: {e}")

b: AnalysisBundle | None = ss.bundle
if b is None:
    st.info("Pick a place and the fire dates in the sidebar, then click **Fetch satellite & weather data**.")
    st.stop()

# --- Sources used (transparency) ---
st.subheader(f"Data for: {b.place_label}")
with st.expander("Data sources used", expanded=True):
    for s in b.sources:
        st.markdown(f"{'✅' if s.ok else '⚠️'} **{s.name}**: {s.detail}")

# --- Key numbers ---
if b.burn:
    c = st.columns(4)
    c[0].metric("Burned area (dNBR ≥ 0.10)", f"{b.burn.burned_ha:,.0f} ha")
    c[1].metric("Moderate/high severity", f"{b.burn.moderate_or_high_ha:,.0f} ha")
    if b.burn.mean_ndvi_pre_burned is not None and b.burn.mean_ndvi_post_burned is not None:
        c[2].metric("NDVI in burned area", f"{b.burn.mean_ndvi_post_burned:.2f}",
                    f"{b.burn.mean_ndvi_post_burned - b.burn.mean_ndvi_pre_burned:+.2f} vs pre-fire")
    c[3].metric("Valid pixels", f"{b.burn.valid_fraction:.0%}")
if b.weather:
    s = b.weather.stats
    c = st.columns(4)
    c[0].metric("Max temp during fire", f"{s['max_temp_during_C']} °C")
    c[1].metric("Min humidity during fire", f"{s['min_humidity_during_pct']} %")
    c[2].metric("Max wind gust", f"{s['max_gust_during_kmh']} km/h")
    c[3].metric("Dry days before fire", s["dry_days_before_fire"])

# --- Images ---
if b.images:
    cols = st.columns(len(b.images))
    for col, img in zip(cols, b.images):
        col.image(img.jpeg, caption=f"{img.title} — {img.source}", width="stretch")
        col.caption(img.note)

if b.weather:
    with st.expander("Daily weather chart"):
        df = pd.DataFrame(b.weather.daily).set_index("time")
        st.line_chart(df[["temperature_2m_max", "relative_humidity_2m_min", "wind_gusts_10m_max"]])
        st.bar_chart(df[["precipitation_sum"]])
        st.caption(f"Fire period: {b.windows.fire_start} to {b.windows.fire_end}. Source: {b.weather.source_url}")

# --- Q&A ---
st.subheader("4. Ask the AI")
for q, a, usage in ss.qa:
    with st.chat_message("user"):
        st.write(q)
    with st.chat_message("assistant"):
        st.markdown(a)
        st.caption(usage)

st.caption("Example questions:")
ex_cols = st.columns(2)
for i, q in enumerate(EXAMPLE_QUESTIONS):
    if ex_cols[i % 2].button(q, width="stretch"):
        ss.question = q
question = st.text_area("Your question", key="question", height=80)
messages = build_messages(b, question or "(question)", [(q, a) for q, a, _ in ss.qa])
n_tokens = estimate_input_tokens(messages, model)
cost = f", ~${n_tokens * price(model)[0] / 1e6:.4f} plus the answer" if price(model) else ""
st.caption(f"Each question sends ~{n_tokens:,} input tokens "
           f"({min(len(b.images), 3)} image(s) at low detail) to {model}{cost}.")

if st.button("Ask AI", type="primary", disabled=not question.strip()):
    with st.spinner(f"Asking {model}..."):
        try:
            ans = ask(messages, model)
            ss.qa.append((question, ans.text, ans.usage_label))
            st.rerun()   # redraw so the new answer appears in the chat above
        except AiError as e:
            st.error(str(e))

with st.expander("Show exactly what is sent to the AI (text part)"):
    st.code(build_context(b), language="text")
