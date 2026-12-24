"""Dependency-free localization helpers for AirIndx."""

import json
import os
import re
from typing import Dict, List

DEFAULT_LOCALE = "en"
SUPPORTED_LOCALES = ("en", "my")
LOCALE_LABELS = {"en": "English", "my": "မြန်မာ"}
PROJECT_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
LOCALES_DIR = os.path.join(PROJECT_ROOT, "locales")
KEY_PATTERN = re.compile(r"^[a-z0-9_.]+$")

_TRANSLATIONS: Dict[str, Dict[str, str]] = {}


def normalize_locale(value) -> str:
    if isinstance(value, str):
        code = value.strip().lower().replace("_", "-")
        if code in SUPPORTED_LOCALES:
            return code
        for supported in SUPPORTED_LOCALES:
            if code == supported or code.startswith(supported + "-"):
                return supported
    return DEFAULT_LOCALE


def _load(locale: str) -> Dict[str, str]:
    code = normalize_locale(locale)
    if code not in _TRANSLATIONS:
        path = os.path.join(LOCALES_DIR, code + ".json")
        try:
            with open(path, "r", encoding="utf-8") as handle:
                data = json.load(handle)
            _TRANSLATIONS[code] = data if isinstance(data, dict) else {}
        except (OSError, ValueError):
            _TRANSLATIONS[code] = {}
    return _TRANSLATIONS[code]


def translate(key: str, locale: str = DEFAULT_LOCALE) -> str:
    if not isinstance(key, str) or not KEY_PATTERN.match(key):
        return ""
    code = normalize_locale(locale)
    localized = _load(code)
    if key in localized:
        return str(localized[key])
    english = _load(DEFAULT_LOCALE)
    return str(english.get(key, key))


def messages(locale: str = DEFAULT_LOCALE) -> Dict[str, str]:
    code = normalize_locale(locale)
    merged = dict(_load(DEFAULT_LOCALE))
    merged.update(_load(code))
    return merged


def client_messages(locale: str = DEFAULT_LOCALE) -> Dict[str, str]:
    return {key: value for key, value in messages(locale).items() if key.startswith("js.")}


def locale_choices() -> List[dict]:
    return [{"code": code, "label": LOCALE_LABELS[code]} for code in SUPPORTED_LOCALES]
