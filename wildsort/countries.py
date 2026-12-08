# Vaanam (c) 2026 Varun Marimuthu - free software under the GNU GPL v3 or later, no warranty (see LICENSE). SPDX-License-Identifier: GPL-3.0-or-later
"""Countries for the species lists: name -> eBird country code. Vaanam keeps places broad on purpose -
a whole country's list (birds from eBird when a key is set, everything else from iNaturalist), used as a
hint, never as a wall: a bird that is not on the list can still be identified."""
from __future__ import annotations

COUNTRIES = {
    "India": "IN", "Sri Lanka": "LK", "Nepal": "NP", "Bhutan": "BT", "Bangladesh": "BD", "Pakistan": "PK",
    "Maldives": "MV", "Myanmar": "MM", "Thailand": "TH", "Malaysia": "MY", "Singapore": "SG",
    "Indonesia": "ID", "Philippines": "PH", "Vietnam": "VN", "Cambodia": "KH", "Laos": "LA", "China": "CN",
    "Taiwan": "TW", "Japan": "JP", "South Korea": "KR", "Mongolia": "MN", "Kazakhstan": "KZ",
    "United Arab Emirates": "AE", "Oman": "OM", "Saudi Arabia": "SA", "Qatar": "QA", "Israel": "IL",
    "Jordan": "JO", "Turkey": "TR", "Iran": "IR", "Egypt": "EG", "Morocco": "MA", "Kenya": "KE",
    "Tanzania": "TZ", "Uganda": "UG", "Rwanda": "RW", "Ethiopia": "ET", "South Africa": "ZA",
    "Botswana": "BW", "Namibia": "NA", "Zambia": "ZM", "Zimbabwe": "ZW", "Madagascar": "MG",
    "Ghana": "GH", "Nigeria": "NG", "United Kingdom": "GB", "Ireland": "IE", "France": "FR", "Spain": "ES",
    "Portugal": "PT", "Germany": "DE", "Netherlands": "NL", "Belgium": "BE", "Switzerland": "CH",
    "Austria": "AT", "Italy": "IT", "Greece": "GR", "Poland": "PL", "Hungary": "HU", "Romania": "RO",
    "Bulgaria": "BG", "Sweden": "SE", "Norway": "NO", "Finland": "FI", "Denmark": "DK", "Iceland": "IS",
    "Russia": "RU", "United States": "US", "Canada": "CA", "Mexico": "MX", "Costa Rica": "CR",
    "Panama": "PA", "Guatemala": "GT", "Belize": "BZ", "Cuba": "CU", "Colombia": "CO", "Ecuador": "EC",
    "Peru": "PE", "Brazil": "BR", "Bolivia": "BO", "Argentina": "AR", "Chile": "CL", "Venezuela": "VE",
    "Australia": "AU", "New Zealand": "NZ", "Papua New Guinea": "PG",
}

# old free-text places that clearly mean India (used once, to move earlier settings to countries)
_INDIA_WORDS = ("india", "kerala", "karnataka", "tamil", "andhra", "telangana", "goa", "maharashtra",
                "gujarat", "rajasthan", "madhya", "uttar", "uttarakhand", "himachal", "kashmir", "ladakh",
                "punjab", "haryana", "delhi", "bihar", "jharkhand", "odisha", "orissa", "bengal", "assam",
                "sikkim", "arunachal", "meghalaya", "manipur", "mizoram", "nagaland", "tripura",
                "chhattisgarh", "andaman", "thattekad", "nilgiri", "coimbatore", "ooty", "bandipur",
                "nagarhole", "kabini", "corbett", "ranthambore", "kaziranga", "bharatpur", "periyar")


def code(name: str) -> str:
    return COUNTRIES.get(name, "")


def names() -> list[str]:
    return sorted(COUNTRIES)


def guess_from_text(text: str) -> list[str]:
    """Countries named (or clearly implied) in an old free-text place."""
    t = (text or "").lower()
    if not t:
        return []
    found = [n for n in COUNTRIES if n.lower() in t]
    if not found and any(w in t for w in _INDIA_WORDS):
        found = ["India"]
    return found


def hint(countries) -> str:
    """Text for the cloud AI and the reports, e.g. 'India, Sri Lanka'."""
    return ", ".join(c for c in countries if c)
