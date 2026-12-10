"""Run the whole data pipeline on a known fire and save the outputs, without the UI.

Usage (from the project folder):
    .venv\\Scripts\\python scripts\\try_fetchers.py            # Evros, Greece, Aug 2023
    .venv\\Scripts\\python scripts\\try_fetchers.py --event rhodes
    .venv\\Scripts\\python scripts\\try_fetchers.py --ask "How big is the burned area?"   # also calls OpenAI
"""
from __future__ import annotations

import argparse
import json
import logging
import sys
from dataclasses import asdict
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from eoapp.events import EVENTS  # noqa: E402
from eoapp.geo import bbox_from_point  # noqa: E402
from eoapp.pipeline import run_analysis  # noqa: E402

OUT = Path(__file__).resolve().parent.parent / "outputs"


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--event", default="evros", choices=sorted(EVENTS))
    ap.add_argument("--ask", help="question to send to the AI model (uses your OpenAI key)")
    ap.add_argument("--model", help="OpenAI model id (default: OPENAI_MODEL from .env)")
    args = ap.parse_args()
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(name)s: %(message)s")

    ev = EVENTS[args.event]
    bbox = bbox_from_point(ev.lat, ev.lon, ev.size_km)
    print(f"Event: {ev.label}\nBBox:  {bbox}\n")
    b = run_analysis(ev.label, bbox, ev.fire_start, ev.fire_end)

    print("Sources:")
    for s in b.sources:
        print(f"  [{'OK ' if s.ok else 'ERR'}] {s.name}: {s.detail}")
    if b.weather:
        print("\nWeather stats:", json.dumps(b.weather.stats, indent=2))
    if b.burn:
        print("\nBurn stats:", json.dumps(asdict(b.burn), indent=2))

    OUT.mkdir(exist_ok=True)
    for i, img in enumerate(b.images, 1):
        p = OUT / f"{args.event}_{i}.jpg"
        p.write_bytes(img.jpeg)
        print(f"Saved {p.name}: {img.title} ({len(img.jpeg) // 1024} KB)")

    if args.ask:
        from eoapp.ai.client import ask
        from eoapp.ai.prompts import build_messages
        ans = ask(build_messages(b, args.ask), args.model)
        print(f"\n--- AI answer ({ans.usage_label}) ---\n{ans.text}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
