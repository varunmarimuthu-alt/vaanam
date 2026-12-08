# Vaanam (c) 2026 Varun Marimuthu - free software under the GNU GPL v3 or later, no warranty (see LICENSE). SPDX-License-Identifier: GPL-3.0-or-later
"""New versions and problem reports, through the GitHub repository (varunmarimuthu-alt/vaanam).

Releases are built, signed and published there by the GitHub workflow; *About > Check for updates* looks
for a newer one. *About > Report a problem* opens a new GitHub issue with the version, Windows version and
the end of today's error log filled in (you can still read and change it before sending)."""
from __future__ import annotations

import platform
import re
from urllib.parse import quote

REPO = "varunmarimuthu-alt/vaanam"
RELEASES = f"https://github.com/{REPO}/releases"
API_LATEST = f"https://api.github.com/repos/{REPO}/releases/latest"


def version_tuple(v: str) -> tuple:
    return tuple(int(x) for x in re.findall(r"\d+", v or "")[:3]) or (0,)


def latest(session=None) -> dict:
    """{"version", "url", "notes"} of the newest release, {"private": True} if the repository cannot be
    read without signing in, or {"error": text}."""
    try:
        if session is None:
            import requests
            session = requests.Session()
        r = session.get(API_LATEST, headers={"Accept": "application/vnd.github+json",
                                             "User-Agent": "Vaanam"}, timeout=20)
        if r.status_code == 404:
            return {"private": True}
        r.raise_for_status()
        d = r.json()
        return {"version": (d.get("tag_name") or "").lstrip("v"), "url": d.get("html_url") or RELEASES,
                "notes": (d.get("body") or "")[:2000]}
    except Exception as e:
        return {"error": str(e)}


def is_newer(remote: str, local: str) -> bool:
    return version_tuple(remote) > version_tuple(local)


def issue_url(version: str, log_tail: str = "", title: str = "Problem: ") -> str:
    body = (f"**What happened?**\n\n\n**What were you doing?**\n\n\n---\nVaanam {version} - "
            f"{platform.system()} {platform.release()} - Python {platform.python_version()}\n")
    if log_tail:
        body += "\n<details><summary>End of today's error log</summary>\n\n```\n" + log_tail + "\n```\n</details>\n"
    body += "\n(Drag the newest files from Tools > Error logs here if you can.)"
    url = f"https://github.com/{REPO}/issues/new?title={quote(title)}&body={quote(body)}"
    while len(url) > 7500 and log_tail:            # browsers and GitHub cap the address length
        log_tail = log_tail[len(log_tail) // 3:]
        return issue_url(version, log_tail, title)
    return url


def log_tail(lines: int = 60) -> str:
    try:
        from . import errorlog
        t = errorlog.today_file().read_text(encoding="utf-8", errors="replace").splitlines()
        return "\n".join(t[-lines:])
    except Exception:
        return ""
