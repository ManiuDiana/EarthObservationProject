"""Known fire events used as presets in the UI and for testing.

Dates and centres are approximate (from news reports and Copernicus EMS activations);
the dNBR map is what actually shows where the fire burned.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import date


@dataclass(frozen=True)
class FireEvent:
    label: str
    lat: float
    lon: float
    size_km: float
    fire_start: date
    fire_end: date


EVENTS = {
    # Largest wildfire recorded in the EU: Alexandroupolis / Dadia forest, Evros region.
    "evros": FireEvent("Evros (Dadia), Greece - Aug 2023", 40.98, 26.00, 40, date(2023, 8, 19), date(2023, 9, 3)),
    # Southern Rhodes, island-wide evacuations.
    "rhodes": FireEvent("Rhodes, Greece - Jul 2023", 36.10, 27.90, 25, date(2023, 7, 18), date(2023, 7, 27)),
}
