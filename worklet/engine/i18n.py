"""Deterministic bilingual (EN / HI) localization and audit message renderer."""

from __future__ import annotations

import json
from functools import lru_cache
from typing import Any

from worklet.config import get_settings

SUPPORTED_LANGUAGES = ("en", "hi")


@lru_cache(maxsize=4)
def load_locale(lang: str) -> dict[str, str]:
    code = lang if lang in SUPPORTED_LANGUAGES else "en"
    path = get_settings().locales_dir / f"{code}.json"
    if not path.exists():
        return {}
    return json.loads(path.read_text(encoding="utf-8"))


def clear_locale_cache() -> None:
    load_locale.cache_clear()


def t(key: str, lang: str = "en", **params: Any) -> str:
    """Render a deterministic localized template without involving an AI model."""
    catalog = load_locale(lang)
    template = catalog.get(key)
    if template is None:
        template = load_locale("en").get(key, key)
    if not params:
        return template
    try:
        return template.format(**params)
    except (KeyError, ValueError):
        return template


def render_bilingual(key: str, **params: Any) -> tuple[str, str]:
    """Return (english_message, hindi_message) for permanent AuditEvent storage."""
    return t(key, "en", **params), t(key, "hi", **params)
