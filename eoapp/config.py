"""Configuration and secrets.

Secrets are read ONLY from environment variables, which python-dotenv fills from the local
.env file (ignored by git). This module never prints or logs secret values.
"""
from __future__ import annotations

import os
from pathlib import Path

from dotenv import load_dotenv

PROJECT_ROOT = Path(__file__).resolve().parent.parent
load_dotenv(PROJECT_ROOT / ".env")

DEFAULT_MODEL = "gpt-4o-mini"
HTTP_TIMEOUT = 45          # seconds; EO servers can be slow, but we never want to hang forever
USER_AGENT = "wildfire-eo-explainer/0.1 (educational project)"


class MissingConfig(Exception):
    """A required setting is missing. The message explains how to fix it."""


def get_openai_key() -> str:
    key = os.getenv("OPENAI_API_KEY", "").strip()
    if not key:
        raise MissingConfig(
            "OPENAI_API_KEY is not set. Copy .env.example to .env in the project folder and put "
            "your key after OPENAI_API_KEY= (no quotes, no spaces). Then restart the app."
        )
    return key


def get_model() -> str:
    return os.getenv("OPENAI_MODEL", "").strip() or DEFAULT_MODEL


def get_cdse_credentials() -> tuple[str, str] | None:
    """Copernicus Data Space OAuth client, or None if not configured (Sentinel-2 analysis is then skipped)."""
    cid = os.getenv("CDSE_CLIENT_ID", "").strip()
    secret = os.getenv("CDSE_CLIENT_SECRET", "").strip()
    return (cid, secret) if cid and secret else None
