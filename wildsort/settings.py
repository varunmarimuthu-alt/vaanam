# Vaanam (c) 2026 Varun Marimuthu - free software under the GNU GPL v3 or later, no warranty (see LICENSE). SPDX-License-Identifier: GPL-3.0-or-later
"""Settings: shipped defaults merged with the user's own settings.

Defaults live in code + config/default_settings.json (replaced on update).
The user's choices live in user_data/settings.json, which updates never touch.
New keys added in a later version appear automatically with their default value.
"""
from __future__ import annotations

import json
import os
from pathlib import Path

from . import APP_DIR

USER_DIR = Path(os.environ.get("WILDSORT_USER_DIR", APP_DIR / "user_data"))
USER_SETTINGS = USER_DIR / "settings.json"
SHIPPED_DEFAULTS = APP_DIR / "config" / "default_settings.json"

DEFAULTS: dict = {
    # ---- recognition
    # offline | gemini | claude | hybrid (offline first, cloud only for unsure photos)
    "engine": "offline",
    "hybrid_cloud": "gemini",
    "species_threshold": 0.50,        # min confidence to file under a species
    "category_threshold": 0.55,       # min confidence for a group (insects, people...)
    "override_threshold": 0.75,       # species score that overrides a "not wildlife" scene guess
    "species_level_groups": ["bird", "mammal"],
    "species_folder_format": "common_sci",   # common_sci | sci_common | common_dash_sci | sci
    # ---- Smart Hybrid (engine "hybrid"): local first, cloud only for unsure photos
    "hybrid_max_cloud": 0,            # most photos sent to the cloud per run (0 = no limit)
    "hybrid_send_hints": True,
    "cloud_fallback": True,           # offline engine: ask the cloud when it fails / is unsure (needs an AI key)        # tell the cloud the local AI's top 3 (it decides itself)
    "scene_model": "clip",            # clip | bioclip (model used to tell people/landscapes apart)
    "device": "auto",                 # auto | cuda | mps | cpu
    "preview_max_size": 2048,
    "batch_size": 0,                  # 0 = automatic (from the GPU's memory)
    # ---- speed (0.11)
    "preview_cache": True,            # decode each RAW once; reuse the preview everywhere
    "preview_cache_gb": 4.0,          # cache size limit; raise it in Settings > Speed if you have the space
    "preview_cache_full": "reset",
    # ---- appearance (0.12): logo and app icon
    "logo_style": "vaanam",           # vaanam | vanam | feather | bird | owl | pugmark | aperture | leaf | lens_bird | monogram | custom
    "logo_palette": "vaanam",         # see branding.PALETTES; "custom" uses logo_bg / logo_fg
    "logo_bg": "#0b2a52",
    "logo_fg": "#7cc8ff",
    "logo_shape": "rounded",          # rounded | circle | squircle | none
    "logo_text": "V",                 # initials for the "Initials" design
    "logo_custom_fit": "fit",         # own picture: fit | fill
    "brand_title": "Vaanam",           # name shown in the top bar and window title
    "accent_from_logo": True,         # use the logo colour for buttons and highlights        # use the logo colour for buttons and highlights    # when the limit is passed: "reset" = empty the cache, "oldest" = trim oldest
    "precision": "auto",              # auto (FP16 on NVIDIA / Intel GPU) | fp32
    "md_image_size": 0,               # MegaDetector input size, 0 = auto (1280 on a GPU, 960 on CPU)
    "workers": 0,                     # CPU threads for reading / decoding, 0 = automatic
    "focus_full_res": False,          # focus check always on the full-resolution preview (slower)
    # ---- MegaDetector (0.2)
    "use_megadetector": True,
    "md_model": "MDV5A",              # MDV5A, MDV5B, MDV1000-redwood, or a path to a .pt file
    "md_threshold": 0.3,
    "md_empty_to_landscapes": False,  # strict: no detection at all -> Landscapes (insects/flowers exempt)
    # ---- bursts (0.2)
    "burst_grouping": True,
    "burst_gap_seconds": 2.0,         # frames closer than this belong to one burst
    "burst_keyframes": True,          # identify only a few frames per burst
    "keyframes_per_burst": 2,
    "burst_max_frames": 80,
    # ---- location (0.2)
    "location_filter": True,          # use the species lists of your countries (as a hint)
    "place": "",                      # where you shot, e.g. "Thattekad Bird Sanctuary": eBird list of its area for
    "place_point": [],                #   birds, its country's list for other wildlife (both only a hint)
    "place_id": 0,
    "recent_places": [],
    "lists_updated": 0,
    "worker_process": True,           # 0.20: heavy work in a separate process (a crash there leaves the window up)               # when the world's species lists were last refreshed (weekly, at startup)
    "countries": [],                  # (0.19) whole-country lists - used only when no place is chosen
    "location_strict": False,         # False: species not on the list can still be identified (preferred)
    "unclear_folder": True,           # frames with no clear animal (a wing, cut off, a speck) -> _Unclear and rejects
    "check_every_frame": True,        # a quick MegaDetector look at every burst frame, not only keyframes
    "learn_from_corrections": True,
    "start_page_seen": 0,             # version of the start page last shown (0.19 asks for the cloud key)
    "split_sizes": [],                # widths of the left / centre / right panels
    "vsplit_sizes": [],               # heights of the main area / Activity panel
    "use_gps": False,                 # photo GPS ignored: the location you type / choose is used
    "use_paired_jpeg": False,         # offline AI: identify from the JPEG instead of the RAW (RAW is faster)
    "cloud_use_jpeg": True,
    "show_tamil_names": True,
    "performance_mode": "auto",
    "stack_bursts": True,             # the grid shows each burst as one stacked thumbnail
    "theme": "dark",                  # dark | light
    "text_scale": 1.0,                # text size in the window: 0.9 - 1.3
    "reference_photos": True,         # download iNaturalist reference photos of look-alike guesses
    "region_hint": "",                # e.g. "Karnataka" or "South India" (also told to cloud engines)
    # ---- 0.21: where and when - the place typed in the setup (spelling forgiven) and the month of the trip
    "trip_month": 0,                  # 1-12; 0 = any month. The month either side counts too (migrants)
    "place_cc": "",                   # the place's country code (eBird / ISO), e.g. "IN"
    "place_country": "",              # its country, e.g. "India" (the fallback list)
    "place_radius_km": 40,            # how far around the place its species list reaches
    "recent_areas": [],               # the places (+ month) whose lists are refreshed every week
    "setup_at_start": True,           # the step-by-step setup opens when Vaanam starts
    "setup_done": False,              # the setup has been finished once (keys are not asked again)
    "keys_asked": False,              # the keys page of the setup was shown (asked once, then only if needed)
    "show_left_panel": False,         # the old settings panel on the left (View menu); hidden in the workflow
    "clear_review_photos": True,      # delete the downloaded photos of each guess after Finalise
    "gps_radius_km": 150,
    "checklist_taxa": ["bird", "mammal", "reptile", "amphibian"],
    "species_filter_file": "",        # optional hand-made list; replaces the automatic checklist
    # ---- eBird bird checklists (0.3)
    "use_ebird": True,
    "ebird_api_key": "",
    "ebird_regions": [],              # eBird region / hotspot codes, e.g. ["IN-KA"] or ["L1234567"]
    "ebird_region_label": "",
    "ebird_preset": "",               # a rough area from the quick-pick list
    # ---- mammal (+ reptile, amphibian) checklists from iNaturalist for the same area (0.5)
    "inat_places": [],                # place names, e.g. ["Karnataka", "Kerala"]
    "inat_point": [],                 # [lat, lng, radius_km] around a national park / hotspot
    "ask_location": True,             # ask where photos were taken when there is no GPS or region
    "ask_ebird_key": True,            # offer to enter the eBird key when the app starts (0.6)
    # ---- what to do with the results
    "output_folder": "",              # empty = a new folder inside the RAW folder (below)
    "output_subfolder": "Vaanam Sorted",  # empty = sort in place, next to the RAW files
    "include_subfolders": False,
    "transfer": "copy",               # copy (originals untouched) | move | none (keywords only, in place)
    "resort_copied": False,           # copy mode: re-sort RAWs an earlier run already copied
    "move_files": True,               # 0.1-0.6 setting, kept so old settings files still load
    "write_xmp": True,
    "life_list": False,               # record sightings (species, date, place) in user_data/lifelist.json                # species keywords into .xmp sidecars (0.2)
    "xmp_keyword_root": "Wildlife",
    "xmp_reject_label": "",           # e.g. "Red" to colour-label focus rejects in Lightroom
    "move_sidecars": True,            # .xmp/.pp3/.dop etc. travel with their RAW
    "move_paired_jpeg": False,        # JPEGs are ignored unless this is on
    # ---- focus culling (0.2)
    "culling": False,                 # off by default; turn on in Settings
    "cull_mode": "subfolders",        # subfolders (<species>/Sharp + <species>/Culled) | flag (keywords only)
    "cull_sharp_folder": "Sharp",
    "cull_reject_folder": "Culled",
    "cull_categories": ["bird", "mammal"],
    "cull_burst_ratio": 0.6,          # reject if below 60% of the sharpest frame in its burst
    "cull_folder_ratio": 0.35,        # reject if below 35% of the species folder's typical sharpness
    # ---- cloud
    "gemini_api_key": "",
    "gemini_model": "gemini-flash-latest",
    "claude_api_key": "",
    "claude_model": "claude-haiku-5-5",
    "cloud_workers": 4,
    "last_input": "",
    "extra_raw_extensions": [],       # e.g. [".xyz"] for a brand-new camera format
    "welcome_done": False,            # the welcome / API keys screen has been shown once
    "first_run_done": False,          # the one-page first start (folder, place, AI) has been shown
}


def _read_json(path: Path) -> dict:
    try:
        with open(path, encoding="utf-8") as f:
            data = json.load(f)
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def load() -> dict:
    s = dict(DEFAULTS)
    s.update(_read_json(SHIPPED_DEFAULTS))
    user = _read_json(USER_SETTINGS)
    s.update(user)
    if "place" not in user and user.get("region_hint"):
        s["place"] = user["region_hint"]           # 0.19.1 and earlier: the typed place / country
    if "countries" not in user and (user.get("region_hint") or user.get("ebird_region_label")):
        from .countries import guess_from_text   # 0.18 and earlier: a free-text place -> its country
        s["countries"] = guess_from_text(user.get("region_hint") or user.get("ebird_region_label"))
    if "transfer" not in user and user.get("move_files") is False:
        s["transfer"] = "none"        # 0.6 and earlier: "Move into species folders" was unticked
    # environment variables win for API keys, so keys never have to live on disk
    for key, env in (("gemini_api_key", "GEMINI_API_KEY"), ("claude_api_key", "ANTHROPIC_API_KEY")):
        if os.environ.get(env):
            s[key] = os.environ[env]
    return s


def save(settings: dict) -> None:
    USER_DIR.mkdir(parents=True, exist_ok=True)
    # only store values that differ from defaults, so future default changes still apply
    base = dict(DEFAULTS)
    base.update(_read_json(SHIPPED_DEFAULTS))
    diff = {k: v for k, v in settings.items() if base.get(k) != v}
    tmp = USER_SETTINGS.with_suffix(".tmp")
    tmp.write_text(json.dumps(diff, indent=2), encoding="utf-8")
    os.replace(tmp, USER_SETTINGS)
