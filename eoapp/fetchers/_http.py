"""Shared HTTP helper: timeouts, one polite retry on rate limits / server hiccups, clear errors."""
from __future__ import annotations

import logging
import time

import requests

from ..config import HTTP_TIMEOUT, USER_AGENT
from ..models import DataUnavailable

log = logging.getLogger(__name__)

RETRY_STATUS = {429, 502, 503, 504}
MAX_WAIT_S = 10


def request(method: str, url: str, source: str, **kwargs) -> requests.Response:
    """Send a request; retry once on 429/5xx; convert failures into DataUnavailable."""
    headers = {"User-Agent": USER_AGENT, **kwargs.pop("headers", {})}
    for attempt in (1, 2):
        try:
            r = requests.request(method, url, headers=headers, timeout=HTTP_TIMEOUT, **kwargs)
        except requests.Timeout:
            raise DataUnavailable(f"{source} did not answer within {HTTP_TIMEOUT} s (timeout).")
        except requests.ConnectionError as e:
            raise DataUnavailable(f"Could not connect to {source}: {e.__class__.__name__}.")
        if r.status_code in RETRY_STATUS and attempt == 1:
            # Honour Retry-After if the server sends it, but never block the UI for long.
            wait = min(float(r.headers.get("Retry-After", 2) or 2), MAX_WAIT_S)
            log.warning("%s returned %s, retrying in %.0f s", source, r.status_code, wait)
            time.sleep(wait)
            continue
        if r.status_code == 429:
            raise DataUnavailable(f"{source} rate limit reached. Wait a minute and try again.")
        if not r.ok:
            # Keep only a short, safe excerpt of the error body (never echo request headers).
            raise DataUnavailable(f"{source} returned HTTP {r.status_code}: {r.text[:200]}")
        return r
    raise AssertionError("unreachable")
