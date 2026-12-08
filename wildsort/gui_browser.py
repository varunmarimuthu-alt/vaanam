# Vaanam (c) 2026 Varun Marimuthu - free for personal, non-commercial use (PolyForm Noncommercial 1.0.0, see LICENSE).
"""Looking a species up on the web: addresses for photo / iNaturalist / Wikipedia / eBird searches, opened
in your own browser. (0.19 had a Chromium browser inside Vaanam; it crashed on some PCs and was removed in
0.19.5 - review now shows three photos of each guess natively.) The ad-block host list is kept for a
possible separate-process browser later. (c) 2026 Varun Marimuthu."""
from __future__ import annotations

from urllib.parse import quote_plus

from .settings import USER_DIR

# ad, tracking and pop-up networks: requests to these hosts (and their subdomains) are blocked
AD_HOSTS = {
    "doubleclick.net", "googlesyndication.com", "googleadservices.com", "google-analytics.com",
    "googletagmanager.com", "googletagservices.com", "adservice.google.com", "pagead2.googlesyndication.com",
    "adnxs.com", "adsrvr.org", "amazon-adsystem.com", "criteo.com", "criteo.net", "taboola.com",
    "outbrain.com", "scorecardresearch.com", "quantserve.com", "rubiconproject.com", "pubmatic.com",
    "openx.net", "casalemedia.com", "moatads.com", "adform.net", "smartadserver.com", "yieldmo.com",
    "media.net", "zedo.com", "bidswitch.net", "3lift.com", "sharethrough.com", "teads.tv", "hotjar.com",
    "advertising.com", "popads.net", "propellerads.com", "exoclick.com", "mgid.com", "revcontent.com",
    "adcolony.com", "connect.facebook.net", "ads.yahoo.com", "ads-twitter.com", "static.ads-twitter.com",
    "adsafeprotected.com", "doubleverify.com", "serving-sys.com", "contextweb.com", "lijit.com",
    "sovrn.com", "indexww.com", "gumgum.com", "33across.com", "yieldlab.net", "adition.com",
    "onetag-sys.com", "id5-sync.com", "omnitagjs.com", "adsco.re", "admixer.net", "inmobi.com",
    "smaato.net", "ad.gt", "adskeeper.co.uk", "trafficjunky.net", "juicyads.com", "popcash.net",
}

SITES = [
    ("Photos", "https://duckduckgo.com/?q={q}&iax=images&ia=images"),
    ("iNaturalist", "https://www.inaturalist.org/taxa/search?q={sci}"),
    ("Wikipedia", "https://en.wikipedia.org/w/index.php?search={sci}"),
    ("eBird", "https://duckduckgo.com/?q=%5Cebird.org+species+{q}"),
    ("Google Images", "https://www.google.com/search?tbm=isch&q={q}"),
]


def blocked(host: str, extra=()) -> bool:
    host = (host or "").lower().strip(".")
    if not host:
        return False
    for d in (*AD_HOSTS, *extra):
        if host == d or host.endswith("." + d):
            return True
    return False


def user_blocklist() -> set[str]:
    """Your own extra hosts to block: user_data/adblock.txt, one per line (# for comments)."""
    try:
        text = (USER_DIR / "adblock.txt").read_text(encoding="utf-8")
    except OSError:
        return set()
    return {ln.split("#")[0].strip().lower() for ln in text.splitlines() if ln.split("#")[0].strip()}


def search_url(site: int, common: str, sci: str, group: str = "bird") -> str:
    name = " ".join(x for x in (common, f'"{sci}"' if sci else "") if x) or sci or common
    q = quote_plus(f"{name} {group}".strip())
    return SITES[site][1].format(q=q, sci=quote_plus(sci or common))
