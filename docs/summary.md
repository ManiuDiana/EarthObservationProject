# One-page summary: Wildfire EO Explainer

## What I built
A Streamlit app that explains a wildfire from free Earth observation data:
- You pick a place and the fire dates.
- The app fetches imagery, Sentinel-2 burn indices and weather.
- It computes burned area and severity.
- An OpenAI model (default gpt-4o-mini, selectable in the UI) explains the result and answers questions, using only that data.

I tested it on the **Evros/Dadia fire, Greece, Aug 2023**:
- The weather data shows the expected fire weather: 36 °C, 16 % minimum humidity, gusts up to 73 km/h, 12 dry days before ignition.
- The VIIRS false colour shows the burn scar clearly.

## Sources compared
| Source | Verdict | Why |
|---|---|---|
| NASA GIBS | **Used** | No account; one WMS call = one image; fire detections + burn-scar false colour. Coarse, and pictures only. |
| Copernicus STAC | **Used, for search only** | No account; finds clear dates and cloud %. Its assets are full tiles, far too big to download for a small box. |
| Sentinel Hub (CDSE) | **Used, core analysis** | Computes NBR/NDVI server-side for just my box at 20 m. Needs a free account; 10k requests/month. |
| Open-Meteo | **Used** | No account; explains *why* the fire spread. One grid cell, 5-day lag. |
| NASA CMR | Not used | Metadata search that overlaps with STAC. |
| Copernicus Browser | Manual validation | Good for eyeballing my results; no API. |

Full notes: [01-data-sources.md](01-data-sources.md).

## EVE vs ChatGPT vs Claude
Hands-on so far: **Q8 only** (same Evros DATA + images). Full write-up: [02-eve-comparison.md](02-eve-comparison.md).

| Model | Relevance for the user | Cost (this question) | Takeaway |
|---|---|---|---|
| **Claude Opus 5.5** | Highest — clear size/severity, reads the maps, strong uncertainty | $0 via work chat (API would cost more) | Best comparative answer |
| **OpenAI gpt-4o-2024-08-06** (confirmed in usage log; not gpt-5-mini) | Good — correct numbers, short Evidence/Limitations | **~$0.0097** measured | Best default inside the app |
| **EVE (hosted)** | Medium — full class table, weak on uncertainty; called mean dNBR 0.564 “high” | $0 | Free EO check; integrate **EFFIS tools**, not necessarily the chat model |

What I learned about EVE from the docs:
- It is a 24B Mistral-Small-3.2 fine-tune specialised for EO, Apache-2.0, with RAG and citations in the hosted chat.
- Self-hosting needs ~55 GB of GPU memory.
- Its `mcp-tool-registry` includes an **EFFIS burnt-area tool**. That is the most useful piece for this app, as an independent check of my burned-area figure.

## Design decisions (and why)
1. **Wildfires** were the best fit: a standard, well-documented index (dNBR), clear before/after dates, and all three sources add something.
2. **The code computes numbers; the AI interprets them.** LLMs cannot measure hectares from a JPEG and will invent figures. This turns "never invent numbers" into a property of the design, not a hope.
3. **STAC to search + Sentinel Hub for pixels**, instead of downloading products: kilobytes instead of hundreds of MB.
4. **Every source is optional.** If one fails or is unconfigured, the others still run, and the failure is passed to the AI so it can say what is missing.
5. **Small images, at most 3, `detail: "low"`:** a flat 2,833 tokens per image for gpt-4o-mini (measured: ~8,000 input tokens and $0.0013 per question with 2 images). Newer models bill ~300 tokens per image. Usage is logged to `outputs/usage.csv`.
6. **WMS 1.1.1 and one bbox convention** (lon/lat everywhere) avoid the classic axis-order bug.
7. **Selectable model:** the list comes live from the API key and is filtered to models this app can use. OpenAI retires gpt-4o-mini on 14 Jan 2027, so a hard-coded model would break the app. Newer models reject a custom `temperature`, so the client retries without it.
8. **Security:** `.gitignore` was the first commit; `.env.example` only; a script plus an optional pre-commit hook scan the whole git history for keys.

## What I'd improve next
- Add the EVE `effis` MCP tool as a fourth source, to cross-check burned area against the official EU product.
- Use the **pre-fire scene closest to ignition**, rather than the least-cloudy mosaic over 30 days, to reduce seasonal-change noise. Add **RdNBR** for sparse vegetation.
- **Sentinel-1 radar** for smoke- or cloud-covered fires, and a recovery time series (monthly NDVI for 1–2 years).
- Count VIIRS fire detections numerically via NASA FIRMS instead of only showing them as dots.
- Draw the area on the map instead of using a centre point plus size.
