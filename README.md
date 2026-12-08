# Vaanam (வானம்) - wildlife RAW photo sorter

*Vaanam* means **sky** in Tamil. Created by **Varun Marimuthu** - © 2026 Varun Marimuthu.
Built with AI assistance (Claude Opus 5.5, Anthropic). Documentation: [docs/USER-GUIDE.md](docs/USER-GUIDE.md),
[docs/ABOUT.md](docs/ABOUT.md).

Point Vaanam at a folder of RAW files from any camera (Nikon - including High Efficiency HE/HE* NEF -, Canon
CR2/CR3, Sony, Fujifilm, OM System/Olympus, Panasonic, Pentax, Leica, Hasselblad, Phase One, Sigma, DNG and
50+ more formats). It identifies what is in each photo and **copies** the files into a new **Vaanam Sorted** folder (your originals are never touched; Move and keywords-only are options):

```
Your RAW folder\
 Vaanam Sorted\
  Birds\
    Common Kingfisher (Alcedo atthis)\
      Sharp\  Culled\                             (only if the focus check is switched on)
    Indian Roller (Coracias benghalensis)\
  Mammals\
    Tiger (Panthera tigris)\
  Other Nature\
    Insects & Spiders\   Flowers & Plants\   Reptiles & Amphibians\   Fish\   Fungi\   Other\
  Not Wildlife\
    People\   Landscapes\   Trees\   Other\        (vehicles, buildings, blurred or empty frames)
  _Needs_Review\                                    (Vaanam was not sure)
    _Unreadable\                                    (RAW files it could not open)
  _Vaanam logs\                                   (what moved where, for Undo, plus a CSV report)
```

* **Output modes** (in the setup's *Files* choice): **Copy** (default - originals never moved, renamed or edited; keywords are
  written into the copies' sidecars), **Move**, or **Leave files where they are** (keywords only, in place).
  Copy checks free disk space first, and a re-run skips photos it already copied.
* **JPEG/HEIF files are ignored** and stay where they are (unless you turn on "also move a JPEG shot together with the RAW").
* **MegaDetector finds the subject first.** The species is identified from a close-up crop, so a small, distant bird
  in a big frame is still recognised; a frame with an animal in it is never filed as a "landscape".
* **Bursts are fast.** Frames taken within 2 s of each other form a burst. Vaanam identifies the 2 sharpest
  keyframes and labels the whole burst from them - a 40-frame hornbill burst costs 2 identifications, not 40.
  If the keyframes disagree (a second subject flew in), it checks every frame of that burst.
* **Place and month.** Type where you shot ("Kabini", "Thattekad", "Masai Mara" - spelling mistakes are fine) and
  the month of the trip. Species recorded there in that season (migrants included) are preferred, then those
  recorded there at other times, then the country's list; the AI decides the rest - a hint, never a wall. The
  lists are kept for offline use and refreshed weekly. Cloud engines are told the place and month too. The GPS
  in photos is not used.
* **Keywords in .xmp sidecars.** Species (common + scientific name) are written as keywords, e.g.
  `Wildlife > Birds > Common Kingfisher > Alcedo atthis`, merged into any existing sidecar without touching your edits.
  Choose "tag only" (untick *Move into species folders*) to keep your own folders and filter by keyword instead.
* **Focus check (off by default; turn on in *Options > More settings*).** Each bird/mammal frame gets a sharpness score on
  the subject. Every species folder then gets two subfolders: **Sharp** and **Culled** (frames much softer than the
  sharpest of their burst, or than the species folder's typical frame). The sharpest frame of each burst is
  tagged "Best of burst". You can rename the subfolders, or choose to only tag Sharp / Culled in the .xmp.
* `.xmp` and other sidecar files move with their RAW, so your edits and ratings stay attached.
* **Identify first**: *Identify* shows exactly where every file would go and moves nothing. *File > Undo last sort* puts
  every file back and removes or restores the keywords it wrote.

## Recognition engines

| Engine | Internet | Cost | Notes |
|---|---|---|---|
| **Offline** | No (after first model download) | Free | BioCLIP 2 (Tree-of-Life model, ~950k species) + CLIP scene check. Uses an NVIDIA GPU if present, otherwise CPU. |
| **Smart Hybrid** | Only for unsure photos | Low | Local AI on the whole shoot first; only the unsure ~5-10% (_Needs_Review keyframes) go to the cloud, as tight animal crops with the local top-3 as hints. Near-cloud accuracy at minimal cost; optional per-run limit. Recommended once you have an API key. |
| **Gemini** / **Claude** | Yes | Per photo | Sends a ~1024 px JPEG preview (never the RAW). Needs an API key (*Options > Keys*). The place and month from the setup are sent with each photo. |

Your own regional list: *Options > More settings > Own species list* takes a CSV with the columns
`common_name,scientific_name,category` (category = bird / mammal / reptile / amphibian) - see
`user_data\species_list_example.csv`. Its common names are used for the folder names.

On the review screen the **AI's top 3 guesses** appear as buttons (keys **1 / 2 / 3**) - one click files the
selected photos under that species.

Accuracy tips: fill in **Where taken** (and press *Check region* once while online). Raise the confidence numbers in
Settings if too many photos land in the wrong species folder; lower them if too many go to *Needs Review*.

### Lightroom / Capture One notes
* Lightroom Classic: for photos already in your catalog, select them and use *Metadata > Read Metadata from Files*.
  New imports pick the keywords up automatically.
* Capture One reads `.xmp` sidecars when importing (default setting).
* DNG files: Lightroom keeps metadata inside the DNG and ignores sidecars; other apps read the sidecar.
* The focus check measures peak sharpness on the detected subject (usually the eye/head when focus is right).
  It is measured strictly inside MegaDetector's box (photos without an animal box are not rated). It is not a dedicated eye detector, so treat *Culled* as a suggestion and skim them before deleting anything.

## Install on Windows

1. Run **`Vaanam-Setup-0.20.2.exe`**. It is signed (publisher "Vaanam") and checks the signed release inside
   itself before installing anything (release key `8651 4316 0DE0 E85F CB2B F8EF 8DE3 3B08`).
   Windows SmartScreen may say "Windows protected your PC" because the certificate is not from a commercial
   certificate authority: click **More info > Run anyway**.
2. In the setup window:
   * **Install to** - pick the **drive** (free space shown) and the **folder**, or press *Browse...*.
     A drive other than C: is suggested. Python is installed privately into that folder - nothing but shortcuts
     goes on C:.
   * **Installation type**:

| | **Hybrid** (recommended) | **Online only** |
|---|---|---|
| Size | about 12 GB | about 0.6 GB |
| Identification | offline AI on your PC, plus cloud AI for unsure photos when you add a key | cloud AI only - needs internet and a Gemini or Claude key |
| Offline / Smart Hybrid engines, MegaDetector, focus check, "only species found there" | yes | greyed out in Vaanam (add the offline AI later: *Install offline AI*) |
| Viewer, life list, eBird, keywords, copy / move, corrections | yes | yes |

   * Options: download the AI models now (5 GB), desktop shortcut, bring settings / life list / AI models from
     an earlier installation (WildSort or Vaanam) - or install into the same folder to update it in place.
3. Press **Install**. Python and the packages download with a progress bar and a live log (10-30 minutes the
   first time for Hybrid). Then **Start Vaanam**. The window title shows the installation type (Hybrid / Online).

Prefer no exe? The zip release still has `Install Vaanam.bat` (same choices, PowerShell window).

## Uninstall

Any of: **Settings > Apps > Installed apps > Vaanam > Uninstall**, **Start menu > Vaanam > Uninstall Vaanam**,
or `uninstall.bat` in the Vaanam folder. It asks whether to keep `user_data` (settings, checklists, AI models)
for a later reinstall. Your photos are never touched.

## Updating

Run `Install Vaanam.bat` from the new version's zip - it finds the existing installation and updates it in place -
or drag the new zip onto `update.bat`. Settings, models and packages are kept; only what changed is installed.
Details: [docs/UPDATING.md](docs/UPDATING.md).

## Species lists for the place and month

When you choose a place and month in the setup, Vaanam builds its species list from iNaturalist research-grade
sightings (birds, mammals, reptiles and amphibians) and, with a free eBird key, eBird's bird list of the district:

1. species recorded around the place in that month and the months either side - residents and migrants;
2. species recorded there at other times of year;
3. the country's list, as the fallback.

The AI's guesses are weighted in that order; a species on no list can still win when the AI is sure (with a
note to check it), and the cloud AI is the next fallback. The lists are kept in Vaanam (*Tools > Species
lists*), refreshed once a week when it starts, and never deleted. Remote places with few records automatically
look further out.

## First start

A short setup asks, one step at a time: your keys (eBird, and Gemini or Claude - only the first time), the photo
folder and where to sort into, the place and month, then builds the species list, asks a few options and offers
to begin. It opens again with *File > New sorting session* (Ctrl+N) or *Change…* at the top; untick *Show this
when Vaanam starts* to skip it. Keys: *Options > Keys*.

## Fast RAW viewer

*Tools > RAW viewer* (or **V** on a selected photo), Start menu *Vaanam Viewer*, or `python -m vaanam view <folder>`.
Shows the camera's embedded preview at screen size - instant, even for 45-60 MP files - and pre-loads the next and
previous photos. **Z** / double-click: 100% (full resolution, drag to pan, navigator in the corner);
**Left / Right**, **Space**, mouse wheel: next / previous; **I**: info (camera, lens, exposure, date, GPS, histogram
with clipping warnings); **F**: full screen; **Esc**: back. If the photo was sorted, its species is shown too.

## Automatic cloud fallback

With the **Offline** engine, photos the offline AI fails on or is unsure about are sent to the cloud AI for a second
opinion (as a crop of the animal, with the offline AI's guesses as hints). If the offline AI is not installed or
will not start, the cloud AI does the whole job. This only happens when a Gemini or Claude key is set - without a
key it is simply ignored. Turn it off under Recognition.

## Life list and eBird (optional)

Tick **Add sightings to my life list** (in the setup's options). From then on every species you sort is recorded with date,
time and place (the place you chose in the setup), in `user_data\lifelist.json`.

* *Tools > Life List*: all species in the order you first photographed them, where and when, days seen, photos.
  Filter birds / mammals, search, open the photos, or save the list as a spreadsheet (CSV).
* **Export to eBird...**: your bird sightings grouped into one checklist per date and place. Enter how many of
  each bird you saw (leave 0 for "present" = X), rename places if you like, and Vaanam writes an
  *eBird Record Format* file. Upload it at **eBird > Submit > Import Data**; eBird shows a preview where you can fix
  names and map places before anything is submitted. Checklists are marked *Incidental* (photography, not a
  complete count). Already-exported sightings are skipped next time.
* Mammals, reptiles and amphibians stay in the life list (eBird only takes birds).

## Using the app (Lightroom-style)

* **Four steps** (bar under the top bar): 1 Identify > 2 Check species folders > 3 Review unsure > 4 Finalise.
  Drag the bars between panels to resize them (also above the Activity panel).
* **The setup** (Ctrl+N, or *Change…* at the top): photo folder, place and month, species list, options. The
  line at the top shows the folder, place and month. (The old settings panel: *View > Settings panel*.)
* **The main area is a file explorer** (back / forward / up and the path): your photo folder and its subfolders
  before Identify, the species folders after.
* **Identify** identifies everything; nothing moves until **Finalise**. Frames with only a wing, cut off or empty go to
  *Unclear and rejects*. A wrong species folder: *Wrong species? Re-identify* on the right (three
  alternatives, ask the AI again, or type it) - the whole folder changes. Review shows the sorter beside three
  photos of each of the AI's guesses; Skip sends a photo to Unclear and rejects. Finalise learns from your
  corrections (More > Corrections log). Status dots: green = sorted, amber = needs review, red = unreadable.
* Use **Show:** (All, Unsure, Birds, Mammals, Best, Rejected) and the search box (English, Tamil or
  scientific name, file name) on the explorer bar, or the **Folders** list on the right, to look at a group.
* **F** / **Y** folders, **Z** zoom the loupe to the animal at 100 %, **C** compare 2-4 photos side by side. Drag photos onto a species in the Folders list.
  **Ctrl+Z** takes back corrections one by one. Green **NEW** = a species new for your life list.
* **Trip report**: a self-contained web page of the shoot (best photo of each species, names, dates, place).
* **Life List**: year and trip lists and a map of your sightings. Light theme and text size: *View* menu.
* **Disk space**: shown in the status bar (click for details); review photos are deleted after Finalise.
* Correct anything in **Assign**: pick or type a folder (*Send selected here*), or flag with **P** sharp,
  **X** culled (with the focus check on these go to Sharp / Culled), **R** needs review. Select many with Shift/Ctrl or **Ctrl+A**.
* **G** grid, **E** / Enter / double-click loupe, **Left/Right** next photo, **Esc** back to grid.
* **Finalise** moves/tags exactly what you see. **Undo** (*File > Undo last sort*) puts everything back.

## Logo and app icon

Click the logo at the top left (or **Options > Logo and app icon**):

* **Design**: feather, bird in flight, owl, pugmark, lens aperture, leaf, bird in the lens, initials (1-3 letters),
  or **My own picture** - any PNG / JPG / ICO; square pictures work best. "Fit" places it on the background,
  "Fill" crops it to the shape. The picture is copied into Vaanam, so the original can be moved.
* **Colours**: Slate, Forest, Kingfisher, Savanna sunset, Hornbill, Flamingo, Monochrome, Light, or your own.
* **Shape**: rounded square, circle, soft square, or no background.
* **Name in the top bar** and **use the logo colour for buttons and highlights** (optional).

Save applies it to the window, taskbar, top bar and viewer straight away and updates the Desktop / Start-menu
shortcuts and the Settings > Apps entry within a few seconds. *Back to the original logo* undoes it.

## Speed: graphics card and CPU

Vaanam picks the fastest hardware by itself (Settings > Engines > Offline device = auto):

| Hardware | What Vaanam does |
|---|---|
| **NVIDIA GeForce / RTX / Quadro** | CUDA build installed automatically; FP16 on tensor cores, TF32, cuDNN autotune, 8-64 photos per batch by VRAM, MegaDetector at 1280 px |
| **Intel Arc graphics** (Core Ultra laptops' integrated "Arc Graphics", Arc A/B cards) | Intel GPU (XPU) build installed automatically; FP16, 16 photos per batch. Windows 11 and a current Intel graphics driver recommended |
| Apple Silicon | Apple GPU (MPS) |
| Older Intel Iris Xe / UHD, AMD Radeon | not supported by PyTorch on Windows - the CPU is used, tuned as below |
| CPU | AI uses the cores not needed for decoding; RAW previews decoded on all other cores in parallel |

On every machine: CPU threads decode and run MegaDetector on the next batch while the AI works on the current
one; each RAW is decoded once into a preview cache (Settings > Speed; 4 GB by default) shared by the burst check,
AI, focus check, grid and viewer, so a second Preview of a folder is several times faster.
When the cache reaches its limit it resets (or, if you choose, drops only the oldest previews); raise the
limit in Settings > Speed if you have the disk space.

After each Preview the Log shows a **speed report** (seconds per photo, time per step, the slowest step and a tip).
To measure your PC without sorting, double-click **`benchmark.bat`** in the Vaanam folder, or:

```
D:\Vaanam\.venv\Scripts\python -m vaanam benchmark "D:\Photos\2026-11 Kabini" -n 50
```

Biggest wins if it is slow: keep photos on an internal SSD (not USB / network), keep the focus check off unless
needed, use Smart Hybrid instead of a cloud-only engine, and on NVIDIA keep the driver current.

## Linux (and macOS)

The Linux edition is the same app with the same choices as the Windows installer:

```
tar xzf Vaanam-0.20.2-linux.tar.gz
cd Vaanam-0.20.2
./install-linux.sh            # checks the signed release, shows this computer's hardware and a recommendation,
                              # asks for the folder (free space shown) and Hybrid / Online only
```

Non-interactive: `./install-linux.sh --target ~/Vaanam --mode hybrid --yes [--no-models] [--no-desktop]`.
It installs PyTorch for the graphics card (NVIDIA: newest CUDA build for RTX 20-series and newer, the previous
one for older cards; Intel Arc: XPU; otherwise CPU), adds *Vaanam* and *Vaanam Viewer* to the applications
menu, and `uninstall-linux.sh` removes it again. Needs Python 3.10-3.13 with venv
(`sudo apt install python3 python3-venv` on Debian / Ubuntu). macOS: `./setup.sh`, then `./vaanam.sh`.

## Command line

```
.venv\Scripts\python -m vaanam sort "D:\Photos\2026-11 Kabini" --dry-run
.venv\Scripts\python -m vaanam sort "D:\Photos\2026-11 Kabini" --engine hybrid --region "Karnataka"
.venv\Scripts\python -m vaanam sort "D:\Photos\2026-11 Kabini" --tag-only
.venv\Scripts\python -m vaanam sort "D:\Photos\2026-11 Kabini" --ebird IN-KA
.venv\Scripts\python -m vaanam undo "D:\Photos\2026-11 Kabini"
```

---
© 2026 Varun Marimuthu. Vaanam was built with AI assistance from Claude Opus 5.5 (Anthropic).

## Licence

Copyright © 2026 Varun Marimuthu. Built with AI assistance from Claude (Anthropic).

Vaanam is free software: you can redistribute it and/or modify it under the terms of the
**GNU General Public License v3.0** or (at your option) any later version. It comes with **no warranty**.
See [LICENSE](LICENSE). Third-party components, AI models and data sources and their licences are listed in
[THIRD-PARTY-NOTICES.md](THIRD-PARTY-NOTICES.md).

**Disclaimer.** The species identifications are made by AI models and can be wrong - check them before
relying on them (for records, eBird submissions or publications). Vaanam copies your photos by default and
never deletes originals unless you choose Move; keep backups all the same. The data services Vaanam uses
have their own terms - for example eBird's data is for non-commercial use only.

