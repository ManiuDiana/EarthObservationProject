# Phase 1: Free EO data sources

Checked against official documentation **and** live test requests on 2 Dec 2026.

Legend for the "Checked" column:
- ✅ = confirmed by a live request from this project
- 📄 = read in the official docs
- ⚠️ = not verified (see the list at the end)

## Summary table

| Source | What it provides | API / endpoint | Auth | Free limits | Format | Latency | Pros for wildfires | Cons | Used in app? |
|---|---|---|---|---|---|---|---|---|---|
| **Copernicus Browser** | Interactive viewer for Sentinel-1/2/3/5P, Landsat, DEM; built-in indices incl. NBR/NDVI | browser.dataspace.copernicus.eu | None to view; account to download/analyse | n/a | Web UI | Same as data | Great for manual checks of my dNBR output and for choosing dates | No API (manual only) | Used for manual validation only |
| **CDSE STAC API** | Search catalogue: Sentinel-2 L2A scenes, dates, cloud %, tile, asset links | `https://stac.dataspace.copernicus.eu/v1/search` (GET+POST) ✅. Collection `sentinel-2-l2a` ✅ | None needed for search ✅ | No separate STAC rate limit found 📄. Downloads: 4 connections, 20 MB/s, 12 TB/month 📄 | JSON (GeoJSON features) | New scenes appear within hours to days ⚠️ | Finds cloud-free pre/post dates and reports cloud % | Links point to full 110 km products (~hundreds of MB); downloading needs auth | ✅ Yes (scene search) |
| **Sentinel Hub Process API (on CDSE)** | On-the-fly processing: any band maths (NBR, NDVI) cut to my bbox, cloud masking via SCL, mosaicking | Token: `https://identity.dataspace.copernicus.eu/auth/realms/CDSE/protocol/openid-connect/token` 📄. Process: `https://sh.dataspace.copernicus.eu/api/v1/process` (answers 401 without token ✅) | Free CDSE account + OAuth client (client_credentials) 📄 | 10,000 requests/month and 10,000 processing units/month; 300/min each 📄 | GeoTIFF (FLOAT32), PNG, JPEG 📄 | Same as Sentinel-2 | 10-20 m resolution; computes indices server-side; tiny downloads; `harmonizeValues` defaults to true 📄 | Needs account; quota; evalscript is a new language (JavaScript) | ✅ Yes (core: dNBR) |
| **NASA GIBS** | Ready-made daily imagery: VIIRS/MODIS true colour, false colour, thermal anomalies (active fires) and 1000+ other layers | WMS: `https://gibs.earthdata.nasa.gov/wms/epsg4326/best/wms.cgi` ✅ (also WMTS) | None 📄✅ | No limits published 📄. In testing ~1 in 10 requests returned a transient XML error, which succeeded on retry ✅ | PNG/JPEG images (no raw values) | Near real-time (hours) for NRT layers ⚠️ | Zero setup. Fire detections and burn-scar false colour are exactly what this use case needs | Coarse (250 m-1 km). Pictures, not measurements: you cannot compute indices | ✅ Yes (context images) |
| **NASA CMR** | Search NASA's catalogue of granules (MODIS, VIIRS, Landsat, FIRMS...) | `https://cmr.earthdata.nasa.gov/search/granules` 📄 | None for public collections; downloading usually needs Earthdata Login 📄 | 429 + Retry-After when overloaded; 180 s hard timeout 📄 | JSON / UMM / ATOM | n/a | Finds the raw MODIS/VIIRS fire products | Metadata only; overlaps with STAC; raw files are big HDF/NetCDF | ❌ No (STAC covers search) |
| **Open-Meteo Historical** | Hourly/daily weather from 1940: temperature, humidity, wind, gusts, rain, VPD, ET0 | `https://archive-api.open-meteo.com/v1/archive` ✅ | None ✅ | Non-commercial only; < 10,000 calls/day, 5,000/hour, 600/min 📄 | JSON | ERA5: 5-day delay 📄 | Explains fire behaviour (heat, dryness, wind) and recovery (rain afterwards) | Reanalysis grid (~9-25 km), so one cell ≠ local conditions; free tier not for commercial use | ✅ Yes (weather) |
| **Open-Meteo Geocoding** | Place name → coordinates (GeoNames) | `https://geocoding-api.open-meteo.com/v1/search` ✅ | None | Same as above | JSON | n/a | Lets users type a place name | Uses local spellings (e.g. "Alexandroupoli", not "Alexandroupolis") ✅ | ✅ Yes (place search) |

## Key facts per source

### Copernicus STAC
- Search via POST with `collections`, `bbox` (lon/lat order), `datetime` interval, `query` on `eo:cloud_cover`, and `sortby`. All of these work ✅.
- For Evros, post-fire (3 Sep–3 Oct 2023) it found scenes with 0% cloud on 12 Sep 2023 ✅.
- The old endpoint `catalogue.dataspace.copernicus.eu/stac` is deprecated (from 17 Nov 2025) 📄.

### Sentinel Hub (CDSE)
- **How to get credentials** 📄:
  1. Register at dataspace.copernicus.eu.
  2. Open https://shapps.dataspace.copernicus.eu/dashboard/#/account/settings.
  3. Go to **User Settings → OAuth clients → Create**.
  4. Copy the client ID and secret immediately: the secret is shown only once.
  5. Put them in `.env` as `CDSE_CLIENT_ID` and `CDSE_CLIENT_SECRET`.
- The token is a JWT, so reuse it until `expires_in`. The app caches it.
- Request body: `input.bounds.bbox` + CRS84, `input.data[].type = "sentinel-2-l2a"`, `dataFilter.timeRange`, `maxCloudCoverage`, `mosaickingOrder: "leastCC"` 📄.
- Quota math for this app: each "Fetch" = 2 Process requests (pre + post) of ≤1000×1000 px. That fits easily in 10,000 requests per month.

### NASA GIBS
- Layer IDs used (all confirmed in the live GetCapabilities) ✅:
  - `VIIRS_NOAA20_CorrectedReflectance_TrueColor`
  - `VIIRS_NOAA20_Thermal_Anomalies_375m_All` (also `_SNPP_`, `_NOAA21_`)
  - `VIIRS_NOAA20_CorrectedReflectance_BandsM11-I2-I1` (fire false colour)
- **WMS 1.1.1 vs 1.3.0:** with EPSG:4326, WMS 1.3.0 uses lat,lon axis order (OGC rule), while 1.1.1 uses lon,lat. I used 1.1.1 so it matches every other API in the app. GIBS's own docs don't spell this out ⚠️. The examples use lon,lat and my live images land in the right place ✅.
- Errors come back as **XML with HTTP 200**, so the code checks the `Content-Type`.

### Open-Meteo
- Daily variables used (exact names confirmed by a live call ✅): `temperature_2m_max`, `relative_humidity_2m_min`, `wind_speed_10m_max`, `wind_gusts_10m_max`, `precipitation_sum`, `vapour_pressure_deficit_max`.
- Data is CC BY 4.0, so the README credits Open-Meteo and ERA5 📄.

## What I could not verify
- GIBS rate limits and maximum WMS image size: not published on the pages read.
- Exact STAC/Sentinel-2 availability latency for new scenes.
- Exact Sentinel Hub output size limit: I used ≤1000 px. The 2500 px figure in the Phase 0 plan comes from memory, not from the CDSE pages read.
- Whether STAC search needs an account: not stated in the docs, but it works anonymously in practice ✅.
- GIBS "NRT within hours": from general knowledge, not confirmed on the pages read.
- NASA FIRMS (fire hotspot API) was out of scope and not checked.
