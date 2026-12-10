"""System prompt and prompt builder.

Design: our code computes every number; the model only interprets them. The context is a
compact plain-text summary (cheap in tokens, easy to read in logs) plus at most 3 small images.
"""
from __future__ import annotations

from ..imaging import to_data_url
from ..models import AnalysisBundle
from .catalog import image_tokens

MAX_IMAGES = 3
IMAGE_DETAIL = "low"   # tokens per image differ by model (see catalog.py)

SYSTEM_PROMPT = """You are an Earth observation (EO) analyst specialising in wildfires.
You explain satellite and weather data to a non-expert user.

Rules:
1. Use ONLY the data provided in the DATA section and the attached images. Do not use outside
   knowledge about this specific event (news reports, official figures), even if you recognise it.
   You MAY use general remote-sensing knowledge to explain what an index or colour means.
2. Never invent numbers. Every number you state must appear in the DATA section, or be a simple
   arithmetic consequence of those numbers (say so if you calculate something, e.g. "about 60%").
3. If the data cannot answer the question, say so plainly and say which data would be needed.
4. Always mention the relevant limitations: spatial resolution (VIIRS ~375-750 m, Sentinel-2 20 m),
   cloud/smoke cover and masked pixels, date gaps, the weather point being a single grid cell,
   and that dNBR severity classes are not field-validated.
5. Images: describe only what is visibly there; they are coarse and approximate. Prefer the computed
   numbers over visual impressions when they disagree, and point out the disagreement.
6. Structure: a direct answer first (2-4 sentences), then "Evidence" as short bullets naming the
   source of each point, then "Limitations" as short bullets. Keep it under 300 words unless asked.
"""


def _fmt(v) -> str:
    return "n/a" if v is None else str(v)


def build_context(b: AnalysisBundle) -> str:
    """Plain-text summary of everything fetched. Missing sources are listed explicitly so the
    model can say 'this was not available' instead of guessing."""
    w = b.windows
    lines = [
        "DATA",
        f"Place: {b.place_label}",
        f"Area of interest: {b.bbox}",
        f"Fire period (user input): {w.fire_start} to {w.fire_end}",
        f"Pre-fire window: {w.pre_start} to {w.pre_end}; post-fire window: {w.post_start} to {w.post_end}",
        "",
        "SOURCES (OK = data received, FAILED/SKIPPED = not available):",
    ]
    lines += [f"- [{'OK' if s.ok else 'FAILED/SKIPPED'}] {s.name}: {s.detail}" for s in b.sources]

    if b.burn:
        s = b.burn
        lines += [
            "",
            "BURN SEVERITY (Sentinel-2 L2A, dNBR = NBR_pre - NBR_post, computed by the app):",
            f"- Pixel size ~{s.pixel_size_m} m; pixels valid in both mosaics: {s.valid_fraction:.0%}",
            f"- Area analysed (valid pixels): {s.area_analysed_ha} ha",
            f"- Burned area (dNBR >= 0.10): {s.burned_ha} ha",
            f"- Moderate or high severity (dNBR >= 0.27): {s.moderate_or_high_ha} ha",
            f"- Mean dNBR within burned pixels: {_fmt(s.mean_dnbr_burned)}",
            f"- Mean NDVI in burned pixels: pre {_fmt(s.mean_ndvi_pre_burned)} -> post {_fmt(s.mean_ndvi_post_burned)}",
            "- Hectares per USGS severity class: " + "; ".join(f"{k}: {v}" for k, v in s.class_ha.items()),
        ]
    for label, search in (("Pre-fire", b.pre_scenes), ("Post-fire", b.post_scenes)):
        if search and search.scenes:
            top = sorted(search.scenes, key=lambda x: x.cloud_cover)[:5]
            lines.append(f"{label} Sentinel-2 scenes (clearest first, tile cloud %): " +
                         ", ".join(f"{x.datetime[:10]} T{x.tile} {x.cloud_cover:.0f}%" for x in top))

    if b.weather:
        u = b.weather.units
        lines += ["", f"WEATHER (Open-Meteo archive, ERA5-based, single grid cell at "
                      f"{b.weather.lat:.3f}, {b.weather.lon:.3f}; {b.weather.start} to {b.weather.end}):"]
        lines += [f"- {k}: {_fmt(v)}" for k, v in b.weather.stats.items()]
        # Short daily table for questions about specific days (values rounded; units in header).
        d = b.weather.daily
        keys = ["temperature_2m_max", "relative_humidity_2m_min", "wind_gusts_10m_max", "precipitation_sum"]
        lines.append("Daily: date | " + " | ".join(f"{k} ({u.get(k, '')})" for k in keys))
        for i, t in enumerate(d["time"]):
            lines.append(t + " | " + " | ".join(_fmt(d.get(k, [None] * len(d["time"]))[i]) for k in keys))

    if b.images:
        lines += ["", "IMAGES ATTACHED (in this order):"]
        for i, img in enumerate(b.images[:MAX_IMAGES], 1):
            lines.append(f"{i}. {img.title} | {img.source} | {img.acquired} | How to read: {img.note}")
    return "\n".join(lines)


def build_messages(b: AnalysisBundle, question: str,
                   history: list[tuple[str, str]] | None = None) -> list[dict]:
    """OpenAI chat messages: system rules + one user message with data, images and the question.
    `history` = earlier (question, answer) pairs, text only, so follow-ups have context."""
    text = build_context(b)
    if history:
        text += "\n\nEARLIER IN THIS CONVERSATION:\n" + "\n".join(
            f"Q: {q}\nA: {a}" for q, a in history[-2:])   # last 2 turns keeps tokens low
    text += f"\n\nQUESTION: {question.strip()}"

    content: list[dict] = [{"type": "text", "text": text}]
    for img in b.images[:MAX_IMAGES]:
        content.append({"type": "image_url",
                        "image_url": {"url": to_data_url(img.jpeg), "detail": IMAGE_DETAIL}})
    return [{"role": "system", "content": SYSTEM_PROMPT}, {"role": "user", "content": content}]


def estimate_input_tokens(messages: list[dict], model: str) -> int:
    """Rough pre-flight estimate: text + the model's tokens per image.

    Uses ~2.3 characters per token, measured on real requests. The usual rule of thumb (4) is for
    prose; our context is mostly numbers and dates, which split into more tokens.
    """
    chars, images = 0, 0
    for m in messages:
        if isinstance(m["content"], str):
            chars += len(m["content"])
        else:
            for part in m["content"]:
                if part["type"] == "text":
                    chars += len(part["text"])
                else:
                    images += 1
    return round(chars / 2.3) + images * image_tokens(model)
