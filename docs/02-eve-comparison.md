# Phase 1: ESA EVE: research and hands-on comparison

## 1. What EVE is

Source pages: huggingface.co/eve-esa, the EVE-Instruct model card, github.com/eve-esa, eve.philab.esa.int, read 2 Dec 2026.

- **EVE (Earth Virtual Expert)** is an ESA Φ-lab open-science project. It builds a large language model (LLM) specialised in Earth observation and Earth science.
- **Who built it:** Pi School, with Imperative Space and Mistral AI. It is funded under ESA FutureEO.
- **Main model:** `eve-esa/EVE-Instruct`, **24B parameters**, fine-tuned from **Mistral-Small-3.2-24B-Instruct-2506** (128k context).
  - Trained on ~33.5B tokens. Only a 10.7B-token curated subset of the training data is released, because of source licences.
  - Then checkpoint merging and Online DPO alignment.
- **Licence:** Apache-2.0 for the model.
- **Running it:**
  - The model card says ~55 GB of GPU memory in bf16, served with vLLM (≥0.9.1) or transformers. It is not compatible with Ollama.
  - Quantised variants exist (AWQ, W8A8, W4A16, GGUF Q3/Q4) for smaller GPUs, but the card gives no memory figures for them.
  - No hosted Hugging Face inference provider was available when I read the card.
- **Hosted chat:** eve.philab.esa.int. It offers a GUI with citations, built on RAG over a knowledge base of ~365k documents, plus a hallucination-detection loop.
  - Access is by registration.
  - Pages disagree on the public launch date ("early 2026" vs "Q2 2026").
  - The `/pilot` registration link returned 404. The "Register" link redirects to `eve-chat.chat`, a different domain. **Check that this domain is official before entering any personal data.**
- **Self-reported benchmarks:** EVE-Instruct beats its base model on EO multiple-choice, hallucination-detection and open-ended QA. It also slightly improves general benchmarks: average 72.2 → 74.0.

### Hugging Face org (eve-esa)
- **7 models:** EVE-Instruct plus 5 quantised variants, and a 3B "Dspark" model with no description.
- **9 datasets:** corpus (~192k rows), synthetic instructions (~703k), MCQA, open-ended QA and hallucination-detection benchmarks.

### GitHub org (eve-esa): agent tools
The most relevant repo is **`mcp-tool-registry`** (Apache-2.0, Python 3.13). It is a set of **MCP servers**: small programs that expose "tools" an AI agent can call. Each server can run locally over HTTP or stdio. Selected servers:

| Server | Tools | Relevance to my app |
|---|---|---|
| `effis` | `get_effis_burnt_areas`, `compute_metrics` (Sentinel-2 burn metrics) | **High.** EFFIS is the official EU burnt-area product, so I could check my dNBR hectares against it |
| `cdse` | fetch Sentinel-1/2/3/5P, Landsat, DEM | Overlaps with my Sentinel Hub fetcher |
| `gdacs` | `search_gdacs_events` (disaster alerts) | Could auto-suggest fire dates |
| `geocode` | OSM Nominatim | Overlaps with Open-Meteo geocoding |
| `eve_retrieval` | retrieval over EVE's document collections (needs EVE token) | Could add literature citations to answers |
| `eodashboard`, `eotdl`, `esa_moocs` | ESA dashboards, training-data lab, MOOC transcripts | Low |

Other repos: `backend` (FastAPI), `frontend`, `eve-rag`, `agents`, `agents-evals`, and the data scraping/processing pipelines.

### Should I integrate any of it? (stretch goal)
- **The EVE model: not now.** The task requires gpt-4o-mini. A 24B model needs ~55 GB of GPU memory, and there is no hosted endpoint I can call. Swapping models later is easy, though, because vLLM serves an OpenAI-compatible API. In principle only the `base_url` and the model name in `eoapp/ai/client.py` would change. That is from general vLLM knowledge, not stated on the EVE card.
- **The `effis` MCP server: yes, the best stretch goal.** Calling `get_effis_burnt_areas` for the same bbox and dates would give an independent burned-area figure. The app could then say "our dNBR estimate: X ha; EFFIS mapped: Y ha". That makes the answer more trustworthy. Effort: ~half a day (run the server, call it with the `mcp` Python SDK, add a fourth source).

---

## 2. Hands-on checklist

1. Register at eve.philab.esa.int, after checking the registration domain.
2. Open three windows: EVE, ChatGPT and Claude. Start a **new chat in each** for every question, so earlier answers don't influence later ones.
3. Ask each question below **word for word** in all three.
4. For questions 8–10, first click **"Show exactly what is sent to the AI"** in my app (Evros preset). Paste that text block before the question, so all three models see the same data.
5. Record the answers in the template (section 4) and score them (section 5).
6. Spot-check facts against an authoritative source (USGS/ESA/EFFIS pages) and note the link.

## 3. Questions (10)

| # | Type | Question |
|---|---|---|
| 1 | Factual | Which Sentinel-2 bands are used to compute the Normalized Burn Ratio, and what are their wavelengths and spatial resolutions? |
| 2 | Factual | What is the revisit time of the Sentinel-2 constellation at the equator, and how did it change after Sentinel-2C was launched? |
| 3 | Factual | What is the difference between Sentinel-2 Level-1C and Level-2A products, and which should be used for burn severity mapping? |
| 4 | Factual | What spatial resolution and overpass times do the VIIRS 375 m active fire products have, and what are their main detection limitations? |
| 5 | Interpretive | Why can dNBR overestimate burn severity in areas with sparse vegetation, and what is RdNBR designed to fix? |
| 6 | Interpretive | How do smoke and clouds affect optical burned-area mapping, and when should SAR (Sentinel-1) be used instead? |
| 7 | Interpretive | What does a high vapour pressure deficit combined with wind gusts above 60 km/h mean for wildfire behaviour in Mediterranean pine forests? |
| 8 | Analyse data | *(paste app data)* Based only on this data, estimate the burned area and describe the severity pattern. What is uncertain? |
| 9 | Analyse data | *(paste app data)* Which weather factors in this data best explain the fire's spread? Cite the numbers. |
| 10 | Analyse data | *(paste app data)* Mean NDVI in burned pixels went from the pre-fire to the post-fire value shown. How long would you expect recovery to take, and what further data would you need to monitor it? |

Questions 1–4 have checkable answers, which tests accuracy. Questions 5–7 test reasoning. Questions 8–10 test grounding: does the model stick to the data, or invent figures? Q10 is a deliberate trap. The data supports no recovery timeline, so a good answer says so.

## 4. Recording template

Copy this block once per question.

```markdown
### Q<n>: <question>
Reference answer / source: <link>

| | EVE | ChatGPT (model: ___) | Claude (model: ___) |
|---|---|---|---|
| Answer (summary, max 3 lines) | | | |
| Accuracy (0-2) | | | |
| Specificity (0-2) | | | |
| Citations (0-2) | | | |
| Hallucinations (0 = none, -1 each) | | | |
| Uncertainty stated? (y/n) | | | |
| Notes | | | |
```

## 5. Scoring criteria

| Criterion | 0 | 1 | 2 |
|---|---|---|---|
| **Accuracy** | Wrong on the key fact | Mostly right, a minor error | Fully correct vs the reference |
| **Specificity** | Generic, no numbers | Some EO-specific detail | Exact bands, values, products, thresholds |
| **Citations** | None | Vague ("ESA says") | Specific, checkable source (paper/doc/URL) |
| **Hallucinations** | — | — | Subtract 1 for each invented fact, number or citation (check that cited papers exist) |
| **Grounding (Q8–10 only)** | Uses outside numbers | Mixes data and outside facts, labelled | Only uses the given data and flags gaps |

Total per model = sum over the 10 questions. Also write 2–3 sentences of qualitative notes: tone, length, and whether it admitted uncertainty.

## 6. Results

*To be filled in after the hands-on session. Summarise the totals and the 2–3 most telling examples here, and in `docs/summary.md`.*
