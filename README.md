# 🔥 Wildfire EO Explainer

A small Streamlit app. You pick a place and the dates of a wildfire. The app then:
- fetches free **satellite imagery, Sentinel-2 burn indices and weather data**;
- **computes burned area and severity** itself;
- sends a compact summary plus up to 3 small images to an **OpenAI model you choose** (default gpt-4o-mini), which explains what the data shows and answers your questions.

![Results](docs/screenshots/results.jpg)

![Asking a question with a chosen model](docs/screenshots/ask.jpg)

| During the fire (VIIRS true colour + active fires) | After the fire (VIIRS M11-I2-I1, burn scar in red) |
|---|---|
| ![during](docs/screenshots/gibs_during_fire.jpg) | ![after](docs/screenshots/gibs_after_fire.jpg) |

*Evros/Dadia fire, Greece, August 2023. Data: NASA GIBS.*

## How it works

```
Streamlit UI ──> pipeline ──> NASA GIBS (WMS)          context images: true colour + fire detections, false colour
 place, dates               ├─> Copernicus STAC         find clear Sentinel-2 dates, cloud %
                            ├─> Sentinel Hub (CDSE)     NBR + NDVI (cloud-masked) -> dNBR computed in numpy
                            └─> Open-Meteo archive      temperature, humidity, wind, gusts, rain, VPD
                                     │
                         prompt builder (text summary + ≤3 JPEGs, low detail)
                                     │
                         OpenAI model (your pick) ──> answer + sources + token cost in the UI
```

**Key design choice:** all numbers (hectares, severity, NDVI change, weather stats) are computed by the code. The model only *interprets* them, so it has nothing to invent. The system prompt also forbids outside facts and requires a "Limitations" section. See [docs/summary.md](docs/summary.md).

## Setup (Windows / PowerShell)

Requires Python 3.11+.

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\python -m pip install -r requirements.txt
Copy-Item .env.example .env
```

Then open `.env` in an editor and fill in:

| Variable | Required? | Where to get it |
|---|---|---|
| `OPENAI_API_KEY` | Yes, for AI answers | Provided by your team lead (or platform.openai.com → API keys) |
| `OPENAI_MODEL` | No (default `gpt-4o-mini`) | The model selected when the app starts. You can switch in the sidebar at any time. |
| `CDSE_CLIENT_ID`, `CDSE_CLIENT_SECRET` | No, but needed for burn severity | Register free at dataspace.copernicus.eu → https://shapps.dataspace.copernicus.eu/dashboard/#/account/settings → **User Settings → OAuth clients → Create**. Copy the secret immediately: it is shown once. |

Without CDSE credentials, the app still shows imagery, scene search and weather, and the AI is told that the dNBR analysis was skipped.

## Run

```powershell
.\.venv\Scripts\streamlit run app.py
```

Then open http://localhost:8501:
1. Choose the **Evros** preset, or search for a place or click the map.
2. Click **Fetch satellite & weather data**.
3. Pick an **OpenAI model** in the sidebar (optional).
4. Ask a question. Each answer shows which model wrote it, its tokens and its cost, so you can ask the same question to several models and compare.

**About the model list:** it is loaded live from your API key, newest first, with prices in USD per 1M input / output tokens. Hidden because this app can't use them: audio, image-generation, `-pro`, `codex` and search models, plus dated snapshots. Some listed models (e.g. `gpt-5`, `gpt-5-mini`) may need a verified OpenAI organization; the app says so if you pick one. Prices are stored in `eoapp/ai/catalog.py` (checked 10 Dec 2026) and need updating by hand.

Pipeline without the UI (saves images to `outputs/`):

```powershell
.\.venv\Scripts\python scripts\try_fetchers.py --event evros
.\.venv\Scripts\python scripts\try_fetchers.py --event evros --ask "How large is the burned area?" --model gpt-4o-mini
```

### Example questions
- How large is the burned area, and how severe was the burn?
- What weather conditions helped the fire spread?
- How much did vegetation (NDVI) drop in the burned area?
- Is there any sign of recovery? *(The data can't show this, so a good answer says so.)*
- What are the main limitations of this data?

## Tests

```powershell
.\.venv\Scripts\python -m pytest            # 27 offline unit tests (no network, no keys)
.\.venv\Scripts\python -m pytest -m live    # real API calls on the Evros fire
```

## Security

- The API key lives only in `.env`, which is in `.gitignore` from the very first commit.
- Check that no secret is tracked or in the git history:
  ```powershell
  .\.venv\Scripts\python scripts\check_secrets.py
  ```
- Optional: run that check automatically before every commit:
  ```powershell
  git config core.hooksPath .githooks
  ```

## Limitations

- **Resolution:** VIIRS images are ~375–750 m. Sentinel-2 dNBR is 20 m for small areas; for 50 km boxes it is coarsened to ~50 m (max 1000 px per side, to save quota).
- **Clouds and smoke:** masked with Sentinel-2's SCL layer and reported as "valid pixels". The GIBS "after" image is the least cloudy of ~8 dates, but clouds can remain.
- **dNBR classes** use the generic USGS thresholds and are not field-validated. Water and snow are masked. Agricultural harvest can look like a burn.
- **Weather** is a single reanalysis grid cell at the box centre (ERA5-based, ~9–25 km), with a ~5-day archive delay.
- **Date windows** are fixed at 30 days before and after the fire. If the post window overlaps late rain or harvest, results can shift.
- **The AI** can still misread images. The prompt tells it to prefer the computed numbers. Answers also differ between models.
- **Model retirement:** OpenAI shuts down gpt-4o-mini, gpt-4o and gpt-4.1 on 14 January 2027 (date from the OpenAI API). The sidebar shows the date for the selected model, and retired models drop out of the list.

## Project structure

```
app.py                 Streamlit UI (thin)
eoapp/
  config.py            .env loading, friendly missing-key errors
  models.py            dataclasses shared across layers
  geo.py               geocoding, bbox, date windows
  fetchers/            gibs.py, stac.py, sentinelhub.py, openmeteo.py (+ _http.py retry helper)
  analysis.py          dNBR, severity classes, hectares
  imaging.py           resize/JPEG, dNBR colours, base64
  pipeline.py          runs all sources; one failing source never stops the others
  ai/prompts.py        system prompt + prompt builder
  ai/catalog.py        which models can be picked, prices, retirement dates
  ai/client.py         OpenAI call, error handling, usage log (outputs/usage.csv)
scripts/               try_fetchers.py, check_secrets.py
tests/                 unit tests + live tests (-m live)
docs/                  plan, data-source notes, EVE comparison, one-page summary
```

## Data credits

- Imagery: NASA GIBS / EOSDIS.
- Sentinel-2: contains modified Copernicus Sentinel data, via the Copernicus Data Space Ecosystem.
- Weather: Open-Meteo.com (CC BY 4.0), based on ECMWF ERA5 / ERA5-Land and IFS.
- Geocoding: GeoNames via Open-Meteo.
