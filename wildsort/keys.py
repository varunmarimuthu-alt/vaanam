# Vaanam (c) 2026 Varun Marimuthu - free software under the GNU GPL v3 or later, no warranty (see LICENSE). SPDX-License-Identifier: GPL-3.0-or-later
"""API keys: where to get them and a quick check that they work (used by the welcome dialog)."""
from __future__ import annotations

EBIRD_URL = "https://ebird.org/api/keygen"
GEMINI_URL = "https://aistudio.google.com/apikey"
CLAUDE_URL = "https://console.anthropic.com/settings/keys"


def _check(session, url, headers) -> str:
    try:
        r = session.get(url, headers=headers, timeout=20)
    except Exception as e:
        return f"could not connect ({e.__class__.__name__})"
    if r.status_code == 200:
        return "ok"
    if r.status_code in (400, 401, 403):
        return "key rejected - check it was copied completely"
    return f"service answered {r.status_code}; try again later"


def test_keys(s: dict, session=None) -> dict[str, str]:
    """{'ebird': 'ok' | message, 'gemini': ..., 'claude': ...} for every key that is filled in."""
    if session is None:
        import requests
        session = requests.Session()
    out = {}
    if s.get("ebird_api_key"):
        out["ebird"] = _check(session, "https://api.ebird.org/v2/ref/region/list/country/world?fmt=json",
                              {"X-eBirdApiToken": s["ebird_api_key"]})
    if s.get("gemini_api_key"):
        out["gemini"] = _check(session, "https://generativelanguage.googleapis.com/v1beta/models",
                               {"x-goog-api-key": s["gemini_api_key"]})
    if s.get("claude_api_key"):
        out["claude"] = _check(session, "https://api.anthropic.com/v1/models",
                               {"x-api-key": s["claude_api_key"], "anthropic-version": "2023-06-01"})
    return out
