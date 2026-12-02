"""OpenAI call with friendly errors and usage/cost logging.

The key is read from the OPENAI_API_KEY environment variable (loaded from .env by config.py).
"""
from __future__ import annotations

import csv
import logging
from dataclasses import dataclass
from datetime import datetime

import openai

from ..config import PROJECT_ROOT, MissingConfig, get_model, get_openai_key

log = logging.getLogger(__name__)

# gpt-4o-mini list prices per 1M tokens (OpenAI model page, checked Dec 2026).
PRICE_IN_PER_M = 0.15
PRICE_OUT_PER_M = 0.60
USAGE_LOG = PROJECT_ROOT / "outputs" / "usage.csv"


class AiError(Exception):
    """Plain-English error for the UI."""


@dataclass
class AiAnswer:
    text: str
    model: str
    input_tokens: int
    output_tokens: int

    @property
    def cost_usd(self) -> float:
        # Approximate: assumes gpt-4o-mini prices even if OPENAI_MODEL is changed.
        return self.input_tokens / 1e6 * PRICE_IN_PER_M + self.output_tokens / 1e6 * PRICE_OUT_PER_M


def ask(messages: list[dict], max_tokens: int = 700) -> AiAnswer:
    try:
        client = openai.OpenAI(api_key=get_openai_key(), timeout=60, max_retries=1)
    except MissingConfig as e:
        raise AiError(str(e)) from None

    model = get_model()
    try:
        resp = client.chat.completions.create(
            model=model, messages=messages, max_tokens=max_tokens,
            temperature=0.2,   # low = more factual, less creative wording
        )
    except openai.AuthenticationError:
        raise AiError("OpenAI rejected the API key (401). Check OPENAI_API_KEY in your .env file.") from None
    except openai.RateLimitError:
        raise AiError("OpenAI rate limit or quota reached (429). Wait a minute, or check your billing/quota.") from None
    except openai.NotFoundError:
        raise AiError(f"Model '{model}' is not available to this API key. Check OPENAI_MODEL in .env.") from None
    except openai.APIConnectionError:
        raise AiError("Could not reach the OpenAI API (network problem or timeout).") from None
    except openai.APIError as e:
        raise AiError(f"OpenAI API error: {e.__class__.__name__}.") from None

    usage = resp.usage
    ans = AiAnswer(text=resp.choices[0].message.content or "", model=resp.model,
                   input_tokens=usage.prompt_tokens if usage else 0,
                   output_tokens=usage.completion_tokens if usage else 0)
    _log_usage(ans)
    return ans


def _log_usage(ans: AiAnswer) -> None:
    log.info("OpenAI %s: %d input + %d output tokens (~$%.4f)",
             ans.model, ans.input_tokens, ans.output_tokens, ans.cost_usd)
    try:
        USAGE_LOG.parent.mkdir(exist_ok=True)
        new = not USAGE_LOG.exists()
        with USAGE_LOG.open("a", newline="") as f:
            w = csv.writer(f)
            if new:
                w.writerow(["timestamp", "model", "input_tokens", "output_tokens", "cost_usd"])
            w.writerow([datetime.now().isoformat(timespec="seconds"), ans.model,
                        ans.input_tokens, ans.output_tokens, f"{ans.cost_usd:.5f}"])
    except OSError:
        log.warning("Could not write usage log", exc_info=True)
