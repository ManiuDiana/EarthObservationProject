"""Which OpenAI models can the user pick, what do they cost, and when do they retire?

The list itself comes live from the API (GET /v1/models), so it always matches what the
user's key can see. That endpoint does not say what a model can DO, so we filter by name.
The filters were checked on 10 Dec 2026 by sending each model a small text + image request.
"""
from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import date

import openai

from ..config import get_openai_key

CHAT_PREFIXES = re.compile(r"^(gpt-\d|o\d|chat-latest)")
NOT_USABLE = re.compile(
    r"audio|transcribe|tts|image|live|realtime"  # other kinds of model (speech, image generation...)
    r"|-pro\b|codex"          # not available on the Chat Completions endpoint this app uses
    r"|search"                # searches the web (breaks our "only the provided data" rule) and ignored the test image
    r"|healthcare"            # specialised for another field
)
DATE_SUFFIX = re.compile(r"-\d{4}-\d{2}-\d{2}$")   # gpt-4o-2024-08-06 is a dated snapshot of gpt-4o

# USD per 1M tokens (input, output): https://developers.openai.com/api/docs/pricing, checked 10 Dec 2026.
# A model missing here still works; the app just shows its cost as unknown.
PRICES = {
    "gpt-6.2-astra": (8.00, 40.00), "gpt-6.2-sol": (2.00, 10.00),
    "gpt-6.1-sol": (2.00, 10.00), "gpt-6.1-terra": (1.00, 5.00),
    "gpt-6-astra": (10.00, 50.00), "gpt-6-sol": (2.00, 10.00), "gpt-6-luna": (0.10, 0.50),
    "gpt-5.6-sol": (5.00, 30.00), "gpt-5.6-terra": (2.00, 12.00), "gpt-5.6-luna": (0.20, 1.20),
    "gpt-5.5": (5.00, 30.00),
    "gpt-5.4": (2.50, 15.00), "gpt-5.4-mini": (0.75, 4.50), "gpt-5.4-nano": (0.20, 1.25),
    "gpt-5.2": (1.75, 14.00), "gpt-5.1": (1.25, 10.00),
    "gpt-5": (1.25, 10.00), "gpt-5-mini": (0.25, 2.00), "gpt-5-nano": (0.05, 0.40),
    "gpt-4.1": (2.00, 8.00), "gpt-4.1-mini": (0.40, 1.60),
    "gpt-4o": (2.50, 10.00), "gpt-4o-mini": (0.15, 0.60),
    "o3": (2.00, 8.00), "chat-latest": (5.00, 30.00),
}

# Input tokens for one low-detail image of up to 512 px. Fixed values are from the OpenAI vision
# guide; the default and gpt-4.1-mini are rounded from our own 512 px test requests.
IMAGE_TOKENS = {"gpt-4o-mini": 2833, "gpt-4o": 85, "gpt-4.1": 85, "gpt-4.1-mini": 415,
                "gpt-5": 70, "gpt-5.1": 70, "o3": 75}
IMAGE_TOKENS_DEFAULT = 310


@dataclass(frozen=True)
class ModelInfo:
    id: str
    created: int = 0
    shutdown: str | None = None    # ISO date on which OpenAI retires the model, if announced

    @property
    def label(self) -> str:
        p = price(self.id)
        return f"{self.id} (${p[0]:.2f} / ${p[1]:.2f})" if p else f"{self.id} (price unknown)"


def base_name(model: str) -> str:
    return DATE_SUFFIX.sub("", model)


def price(model: str) -> tuple[float, float] | None:
    return PRICES.get(base_name(model))


def image_tokens(model: str) -> int:
    return IMAGE_TOKENS.get(base_name(model), IMAGE_TOKENS_DEFAULT)


def select_usable(models: list[ModelInfo], keep: str = "", today: date | None = None) -> list[ModelInfo]:
    """Keep the chat models this app can use, newest first.

    Dated snapshots are hidden because they duplicate the plain name, except `keep`
    (the model configured in .env), which the user asked for explicitly.
    """
    today_iso = (today or date.today()).isoformat()
    usable = [m for m in models
              if CHAT_PREFIXES.search(m.id) and not NOT_USABLE.search(m.id)
              and (m.id == keep or not DATE_SUFFIX.search(m.id))
              and not (m.shutdown and m.shutdown <= today_iso)]
    return sorted(usable, key=lambda m: (-m.created, m.id))


def fetch_models() -> list[ModelInfo]:
    """All models visible to the configured key (free call, uses no tokens)."""
    client = openai.OpenAI(api_key=get_openai_key(), timeout=15, max_retries=0)
    return [ModelInfo(m.id, m.created or 0, getattr(m, "shutdown_date", None)) for m in client.models.list()]
