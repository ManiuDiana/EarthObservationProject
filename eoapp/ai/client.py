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
from .catalog import price

log = logging.getLogger(__name__)

# Upper limit on the answer. Reasoning models also spend hidden "thinking" tokens from this
# budget, so it is generous; the system prompt is what keeps the visible answer short.
MAX_OUTPUT_TOKENS = 4000
TEMPERATURE = 0.2   # low = more factual, less creative wording
_no_temperature: set[str] = set()   # models that turned out to reject a custom temperature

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
    def cost_usd(self) -> float | None:
        """List-price estimate, or None if we have no price for this model."""
        p = price(self.model)
        return (self.input_tokens * p[0] + self.output_tokens * p[1]) / 1e6 if p else None

    @property
    def usage_label(self) -> str:
        cost = "cost unknown" if self.cost_usd is None else f"~${self.cost_usd:.4f}"
        return f"{self.model}: {self.input_tokens:,} input + {self.output_tokens:,} output tokens ({cost})"


def _create(client: openai.OpenAI, model: str, messages: list[dict], max_tokens: int):
    """Chat completion that works for both classic and reasoning models.

    Newer models only accept the default temperature. The API does not tell us which, so we
    try once, and on that specific (free) 400 error retry without it and remember the model.
    """
    args = {"model": model, "messages": messages, "max_completion_tokens": max_tokens}
    if model not in _no_temperature:
        try:
            return client.chat.completions.create(**args, temperature=TEMPERATURE)
        except openai.BadRequestError as e:
            if "temperature" not in str(e):
                raise
            _no_temperature.add(model)
    return client.chat.completions.create(**args)


def ask(messages: list[dict], model: str | None = None, max_tokens: int = MAX_OUTPUT_TOKENS) -> AiAnswer:
    """Send the messages to `model` (default: OPENAI_MODEL from .env)."""
    try:
        client = openai.OpenAI(api_key=get_openai_key(), timeout=120, max_retries=1)
    except MissingConfig as e:
        raise AiError(str(e)) from None

    model = model or get_model()
    try:
        resp = _create(client, model, messages, max_tokens)
    except openai.AuthenticationError:
        raise AiError("OpenAI rejected the API key (401). Check OPENAI_API_KEY in your .env file.") from None
    except openai.RateLimitError:
        raise AiError("OpenAI rate limit or quota reached (429). Wait a minute, or check your billing/quota.") from None
    except (openai.NotFoundError, openai.PermissionDeniedError) as e:
        if "must be verified" in str(e):
            raise AiError(f"OpenAI requires a verified organization to use '{model}'. Pick another model, or ask "
                          "the key owner to verify at platform.openai.com > Settings > Organization.") from None
        raise AiError(f"Model '{model}' cannot be used with this API key. Pick another model.") from None
    except openai.BadRequestError:
        log.exception("Request rejected by %s", model)
        raise AiError(f"Model '{model}' rejected the request. Pick another model.") from None
    except openai.APIConnectionError:
        raise AiError("Could not reach the OpenAI API (network problem or timeout).") from None
    except openai.APIError as e:
        raise AiError(f"OpenAI API error: {e.__class__.__name__}.") from None

    usage = resp.usage
    ans = AiAnswer(text=resp.choices[0].message.content or "", model=resp.model,
                   input_tokens=usage.prompt_tokens if usage else 0,
                   output_tokens=usage.completion_tokens if usage else 0)
    _log_usage(ans)   # log first: an empty answer still costs money
    if not ans.text.strip():
        raise AiError(f"Model '{model}' returned an empty answer ({ans.output_tokens:,} output tokens used). "
                      "Try again or pick another model.")
    return ans


def _log_usage(ans: AiAnswer) -> None:
    log.info("OpenAI %s", ans.usage_label)
    try:
        USAGE_LOG.parent.mkdir(exist_ok=True)
        new = not USAGE_LOG.exists()
        with USAGE_LOG.open("a", newline="") as f:
            w = csv.writer(f)
            if new:
                w.writerow(["timestamp", "model", "input_tokens", "output_tokens", "cost_usd"])
            w.writerow([datetime.now().isoformat(timespec="seconds"), ans.model,
                        ans.input_tokens, ans.output_tokens, "" if ans.cost_usd is None else f"{ans.cost_usd:.5f}"])
    except OSError:
        log.warning("Could not write usage log", exc_info=True)
