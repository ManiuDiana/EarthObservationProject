# Phase 0 — Plan

**Use case:** Wildfires: burned area and post-fire vegetation loss.
**Stack:** Python 3.11+, Streamlit, `requests`, `openai`, `python-dotenv`, `Pillow`, `numpy`.
**Time budget:** 2 days.

---

## 1. Should the use case stay wildfires?

Yes, keep it. Wildfires are the best fit of the five options for a 2-day app:

| Why | Detail |
|---|---|
| Strong, standard signal | dNBR (difference in Normalized Burn Ratio, pre minus post) is the standard burn-severity index. It has published severity thresholds (USGS/Key & Benson), so the numbers are defensible and the model can be told what they mean. |
| Clear before/after | Fires have well-defined dates, so a "before vs after" comparison is easy to explain. Floods are often hidden under cloud (you'd need radar, which is harder). Droughts and crop health play out over months and need time series. |
| All three sources add something | Imagery shows *where*, the index shows *how bad*, weather shows *why it spread*. |
| Easy to test | Large, well-documented events exist with clear skies. |

---

## 2. Architecture

```mermaid
flowchart LR
    UI[Streamlit UI<br/>place, dates, question] --> GEO[Geo helpers<br/>place to bbox,<br/>derive pre/post windows]
    GEO --> F1[GIBS fetcher<br/>true color + fire detections]
    GEO --> F2[STAC search<br/>find low-cloud S2 scenes]
    F2 --> F3[Sentinel Hub fetcher<br/>NBR pre and post]
    GEO --> F4[Open-Meteo fetcher<br/>weather around fire]
    F3 --> AN[Analysis<br/>dNBR + severity areas]
    F1 --> PB[Prompt builder<br/>text summary + 1-3 small images]
    AN --> PB
    F4 --> PB
    PB --> AI[OpenAI client<br/>gpt-4o-mini]
    AI --> OUT[Display<br/>images, numbers, answer, sources used]
```

Design choices:

- **One fetcher per source, each returning a typed dataclass** (e.g. `WeatherSummary`, `GibsImage`). Each fetcher can be tested alone, and the prompt builder doesn't need to know any API details.
- **The app computes the numbers; the model explains them.** dNBR statistics come from `numpy`, not from the model reading pixels. LLMs are bad at measuring things from images and will invent figures. This makes "never invent numbers" a property of the design, not just a line in the prompt.
- **The user picks the fire dates and the app works out the windows.** Pre-fire window = 30 days before start. Post-fire window = end date to 30 days after. The user thinks about the fire, not about satellite scenes.
- **Place input:** Open-Meteo's free Geocoding API (no key) turns a name into lat/lon, plus a "size (km)" slider for the bbox. A map with the bbox drawn on it is shown for confirmation (`streamlit-folium`). Drawing a bbox on the map is a stretch goal.
- **Cache every fetch with `st.cache_data`** so re-asking a question doesn't re-download data or burn Sentinel Hub quota.

---

## 3. Data source recommendation

| Source | Role | Verdict |
|---|---|---|
| **NASA GIBS (WMS)** | Context imagery for the fire dates: VIIRS true color, VIIRS thermal anomalies (active fire detections), and a SWIR false-colour layer where burn scars appear dark red/brown | **Use.** No account. One WMS `GetMap` call returns one image for a bbox, so there are no tiles to stitch. Coarse (250 m to 1 km) but daily. |
| **Copernicus STAC** | Search Sentinel-2 L2A scenes in the pre/post windows and pick the least-cloudy dates; report cloud % | **Use for search only.** No account. It returns metadata and links to full 110 km tiles (hundreds of MB, download needs auth), so it is the wrong tool for pixels. |
| **Copernicus Sentinel Hub (Process API)** | Compute NBR = (B8A − B12)/(B8A + B12) server-side for exactly our bbox, pre and post, with clouds masked using the scene classification layer (SCL) | **Use. This is the core of the analysis.** Needs a free CDSE account plus OAuth client credentials. Returns a small array for the bbox only, at 10–20 m resolution. |
| **Open-Meteo (Historical/Archive API)** | Daily max temperature, min relative humidity, max wind speed and gusts, precipitation for the 30 days around the fire | **Use.** No account. Explains fire behaviour (hot, dry, windy) and possible regrowth (rain afterwards). |
| NASA CMR | Search NASA granules | **Skip for the app.** It overlaps with STAC and gives metadata, not analysis-ready data. Cover it in the research notes only. |
| *(Stretch)* NASA FIRMS | Fire hotspot points, so you could say "N detections" | Not in the task list and needs a free MAP_KEY. Only if time allows. |

So the app uses **3 providers (NASA GIBS, Copernicus, Open-Meteo) and 4 endpoints**. Your original idea was right. The one change: STAC alone can't give you dNBR without heavy downloads, so STAC finds the dates and Sentinel Hub produces the pixels.

---

## 4. Risks and mitigations

| Risk | Impact | Mitigation |
|---|---|---|
| **Cloud and smoke cover** | Pre or post scene is useless; smoke during the fire hides the ground | Filter STAC by `eo:cloud_cover` < 20%. Mask clouds with the SCL band in the evalscript. Report the % of valid pixels to the model and the user. Use the post-fire window *after* the fire (no smoke). |
| **No imagery in date range** | Empty results | Sentinel-2 revisits every ~5 days. Widen the window automatically (30, then 60 days) and tell the user. GIBS VIIRS is daily but can have swath gaps, so try ±1 day. |
| **Open-Meteo archive lag** | Last few days missing | The archive (ERA5-based) lags by a few days. Very recent fires need the forecast API's `past_days`. Show this as a limitation. |
| **bbox / axis order** | Wrong place, silently | One internal convention: `(min_lon, min_lat, max_lon, max_lat)`. WMS 1.3.0 with EPSG:4326 expects **lat,lon order**, a classic bug, so use WMS 1.1.1 or swap explicitly. Unit-test the helper. |
| **bbox too big or too small** | Sentinel Hub output limit (2500 px per side), quota burn, or a meaningless 3-pixel image | Clamp size to 2–50 km. Pick resolution so the output is ≤ ~1000 px. |
| **Image size vs gpt-4o-mini** | Cost and tokens grow with image tiles | Resize to ≤ 512–768 px, JPEG ~80%. Send at most 3 images. Try `detail: "low"` first. To verify in Phase 3: gpt-4o-mini counts image tokens differently from gpt-4o, so check the OpenAI vision pricing page. |
| **Rate limits and quota** | 429 errors | Sentinel Hub free tier has monthly processing units and request limits; Open-Meteo has a free daily call limit (non-commercial); OpenAI has per-tier limits. Caching, timeouts, and one retry with backoff. Exact numbers to be verified in Phase 1. |
| **Sentinel-2 processing baseline 04.00 (Jan 2022)** | Reflectance offset breaks indices across 2022 | Sentinel Hub harmonizes values by default (to verify). Note it in the limitations. |
| **MODIS Terra/Aqua ageing** | Layers may degrade or stop | Prefer VIIRS (SNPP/NOAA-20/21) layers in GIBS. |
| **Model hallucination** | Made-up numbers or claims | Numbers computed in code. Strict system prompt. Data-sufficiency flags passed in the prompt (e.g. "post-fire valid pixels: 42%"). |
| **Secret leakage** | Key on GitHub | `.gitignore` *before* the first commit. `.env.example` only. Also ignore `.claude/settings.local.json`. Secret scan before every push (Phase 5). |

---

## 5. Test event

**Evros / Dadia fire, Greece, August 2023.** It was reported as the largest wildfire recorded in the EU (around 900 km²). It sits in a Mediterranean summer (mostly clear skies), was mapped by Copernicus EMS (an external reference to check your dNBR against), and fits ESA/Copernicus themes.

- Approx. centre: 41.0 N, 26.1 E (bbox to be refined in Phase 2 against EMS maps)
- Fire dates: ~19 Aug – early Sep 2023
- Backup: Rhodes, Greece, July 2023 (smaller and faster to test).

---

## 6. Repo structure

```
EarthObservationProject/
├── app.py                    # Streamlit entry point (UI only)
├── eoapp/
│   ├── config.py             # loads .env, friendly error if a key is missing
│   ├── models.py             # dataclasses: BBox, WeatherSummary, GibsImage, BurnStats...
│   ├── geo.py                # geocoding, bbox from point+size, date windows
│   ├── imaging.py            # resize/compress, base64 encode, colourise dNBR
│   ├── analysis.py           # dNBR, severity classes, burned area (ha)
│   ├── fetchers/
│   │   ├── gibs.py
│   │   ├── stac.py
│   │   ├── sentinelhub.py
│   │   └── openmeteo.py
│   └── ai/
│       ├── prompts.py        # system prompt + prompt builder
│       └── client.py         # OpenAI call + usage logging
├── tests/                    # pytest, one file per module
├── scripts/
│   └── try_fetchers.py       # run all fetchers on the test event
├── docs/
│   ├── 00-plan.md
│   ├── 01-data-sources.md
│   ├── 02-eve-comparison.md
│   ├── summary.md            # the one-page write-up
│   └── screenshots/
├── .env.example
├── .gitignore
├── requirements.txt
└── README.md
```

Why a package (`eoapp/`) separate from `app.py`: the logic can be tested without Streamlit running, and the UI stays thin.

---

## 7. First 5 commits

1. `chore: add .gitignore and .env.example`: no code yet. `.env`, `.venv/`, `__pycache__/`, `.claude/settings.local.json` and output folders are ignored from the very first commit.
2. `docs: add Phase 0 plan`: this file plus a README stub.
3. `feat: project skeleton and config loader`: `requirements.txt`, `eoapp/config.py` (python-dotenv, clear message if `OPENAI_API_KEY` is missing), `models.py`, `geo.py` with bbox tests.
4. `feat: Open-Meteo weather fetcher`: the simplest API, no auth, builds confidence, with a test on the Evros dates.
5. `feat: NASA GIBS imagery fetcher`: WMS GetMap, resize, test.

Then: STAC search, Sentinel Hub NBR, dNBR analysis, AI layer, UI, then polish and docs.

---

## 8. Two-day schedule

| When | Work |
|---|---|
| Day 1 AM | Phase 1: research notes. Register for EVE and CDSE (the account approval can take a while, so do it first). Run the EVE questions. |
| Day 1 PM | Phase 2: all four fetchers plus analysis, tested on Evros. |
| Day 2 AM | Phase 3 + 4: prompt, OpenAI call, Streamlit UI. |
| Day 2 PM | Phase 5: security check, README, screenshots, summary, final EVE comparison. |
