# EVE vs OpenAI vs Claude (one page)

## What EVE is
EVE (Earth Virtual Expert) is ESA Φ-lab’s EO-specialised LLM: `eve-esa/EVE-Instruct` (24B, from Mistral-Small-3.2, Apache-2.0). Hosted chat: eve.philab.esa.int (RAG + citations). Self-hosting needs ~55 GB GPU. GitHub `mcp-tool-registry` exposes agent tools; the useful one for this app is **EFFIS burnt area**, as an independent check of our dNBR hectares.

## Hands-on test (Q8 only)
Same Evros/Dadia DATA + images + question for all three: *estimate burned area, describe severity, what is uncertain?*  
App numbers: **80,440 ha** burned; **61,837 ha** moderate/high; mean dNBR **0.564**; NDVI **0.674 → 0.289**.

| | EVE (hosted chat) | OpenAI `gpt-4o-2024-08-06` | Claude Opus 5.5 |
|---|---|---|---|
| What it did well | Full class table; stuck to the numbers | Clear Evidence / Limitations; ~**$0.01** | Best structure; reads maps; strong uncertainty |
| Weak spot | Little uncertainty; called 0.564 “high” (it’s moderate-high) | Thin on spatial pattern | Costly if used via API |
| Cost here | $0 | ~$0.0097 (usage.csv) | $0 via work chat |
| User relevance | Medium | Medium | **High** |

## Verdict
**Claude** gave the most useful answer for a non-expert. **gpt-4o** is the right default in the app (cheap, already wired). **EVE** is a free EO check; integrate its **EFFIS tool**, not the chat model, as the next stretch goal.

Keep OpenAI in Streamlit. Use Claude/EVE for occasional side-by-side review.
