# Third-party notices

Vaanam (c) 2026 Varun Marimuthu - licensed under the GNU General Public License v3.0 or later (see LICENSE).
Vaanam copies photos into the output folder by default and never deletes originals unless you choose Move;
keep your own backups of irreplaceable photos all the same.

Vaanam is built on the work of many others. This file names every program,
library, AI model and data source it uses or downloads, with its licence or terms as published by its
authors (check the linked project for the authoritative text). Nothing listed here is owned by Vaanam's
author; all trademarks belong to their owners.

## Installed with Vaanam (Python packages)

| Component | Used for | Licence |
|---|---|---|
| [Python](https://www.python.org) | the language Vaanam is written in | PSF License |
| [PySide6 / Qt for Python](https://www.qt.io/qt-for-python) and [Qt](https://www.qt.io) | the window | LGPL-3.0 (Qt for Python and Qt) |
| [rawpy](https://github.com/letmaik/rawpy) | reading RAW files | MIT |
| [LibRaw](https://www.libraw.org) (inside rawpy) | RAW decoding for every camera brand | LGPL-2.1 or CDDL-1.0 |
| [Pillow](https://python-pillow.org) | images, thumbnails, the logo | MIT-CMU (HPND) |
| [NumPy](https://numpy.org) | number crunching | BSD-3-Clause |
| [ExifRead](https://github.com/ianare/exif-py) | capture times and camera details | BSD-3-Clause |
| [Requests](https://requests.readthedocs.io) | talking to iNaturalist, eBird, Wikidata and the cloud AIs | Apache-2.0 |

## Offline AI (Hybrid installation)

| Component | Used for | Licence / terms |
|---|---|---|
| [PyTorch](https://pytorch.org) and torchvision | running the AI models | BSD-3-Clause |
| [pybioclip](https://github.com/Imageomics/pybioclip) | species recognition | MIT |
| [BioCLIP 2](https://huggingface.co/imageomics/bioclip-2) model (Imageomics Institute) | the offline species model | see its model card on Hugging Face |
| [OpenCLIP](https://github.com/mlfoundations/open_clip) | model loading (used by pybioclip) | MIT |
| [Hugging Face Hub](https://github.com/huggingface/huggingface_hub) | downloading the model | Apache-2.0 |
| [MegaDetector](https://github.com/agentmorris/MegaDetector) (MDv5a model and `megadetector` package) | finding the animal in each frame | MIT |
| YOLOv5 code by [Ultralytics](https://github.com/ultralytics/yolov5) (used inside MegaDetector v5) | the detector network | AGPL-3.0 (may be combined with Vaanam's GPL-3.0: GPL section 13) |

## Data and web services (used over the internet; nothing is bundled)

| Source | Used for | Terms |
|---|---|---|
| [iNaturalist](https://www.inaturalist.org) API | species lists for a place (by month) and its country, place suggestions, Tamil names, reference photos | [iNaturalist API terms](https://www.inaturalist.org/pages/api+reference); observations and photos belong to their observers, under the licence shown with each (reference photos are shown with their credit) |
| [eBird](https://ebird.org) API (Cornell Lab of Ornithology) | bird lists and English / Tamil bird names (with your own key) | [eBird API Terms of Use](https://www.birds.cornell.edu/home/ebird-api-terms-of-use/) - non-commercial use |
| [Photon](https://photon.komoot.io) by komoot, on [OpenStreetMap](https://www.openstreetmap.org/copyright) data | finding the place you type (spelling mistakes forgiven) | Photon: Apache-2.0; data (c) OpenStreetMap contributors, ODbL |
| [Wikidata](https://www.wikidata.org) | Tamil names (from Tamil Wikipedia editors) | CC0 1.0 |
| [OpenStreetMap](https://www.openstreetmap.org/copyright) map tiles | the Life List sightings map | (c) OpenStreetMap contributors, ODbL |
| [Leaflet](https://leafletjs.com) (loaded by the sightings map page) | the map viewer | BSD-2-Clause |
| [Google Gemini API](https://ai.google.dev) | cloud AI, with your own key | Google's API terms |
| [Anthropic Claude API](https://www.anthropic.com) | cloud AI, with your own key | Anthropic's API terms |
| [iNaturalist](https://www.inaturalist.org) photos | photos of each guess in review (photographer and licence shown with every photo) | each photo's own licence (mostly Creative Commons) |

## The Windows installer

| Component | Used for | Licence |
|---|---|---|
| [Go](https://go.dev) and its standard library | the installer program (Vaanam-Setup.exe) | BSD-3-Clause |
| Windows PowerShell, WScript.Shell | creating shortcuts (part of Windows) | Microsoft Windows licence |

Fonts: Segoe UI, Nirmala UI and Latha are Windows system fonts; they are used, not bundled.

## Built with

Vaanam was designed by Varun Marimuthu and written with AI assistance from **Claude** (Anthropic) -
see docs/ABOUT.md.
