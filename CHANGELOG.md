# Changelog

## 0.21.1 - 2026-12-09 - GNU GPL v3, fixes from a full review
* **Licence: GNU General Public License v3 (or later), like Imai.** Vaanam is free software: use it, study it,
  share it and change it; versions you share must stay under the GPL, with their source. The GPL does not
  allow a "non-commercial only" condition, so that is gone; the disclaimer stays (the AI can be wrong, keep
  backups) and the data services keep their own terms (eBird data: non-commercial). Every source file says so.
* **Fixed: "Begin identification" with a new photo folder** could start before the folder was read, and the
  window could then jump back to the unidentified folder in the middle of identifying. It now waits for the
  folder. Changing to another folder while a session is not finalised asks first.
* **Fixed: a place typed in the old settings panel kept the previous place's country** (a Kenya trip could
  fall back to India's list). Its country is now looked up.
* **Fixed: Identify without a place** asked through the old place box (no month, no spelling help) - even if
  you had chosen "no species list" in the setup. It now offers the setup's place and month, once, and
  respects "no species list".
* **Fixed: Identify without a photo folder** pointed to the hidden settings panel; it opens the setup.
* The setup: typing a new place clears the old choice until the new search answers; offline it says it could
  not search (not "check the spelling"); *Build again* downloads the list afresh; "Any month" is remembered.
* Places used for identifying join the weekly refresh of the species lists (not only those built in the setup).
* About 500 lines of old code removed (the countries picker, the old start page, gallery and rename dialogs,
  the old eBird and location panels). README and user guide brought up to date with 0.21; the place search
  (Photon / OpenStreetMap) added to the third-party notices.

## 0.21.0 - 2026-12-08 - setup step by step, place and month, file explorer
* **A step-by-step setup when Vaanam starts** (and File > New sorting session, Ctrl+N): your keys (eBird,
  Gemini or Claude - asked only the first time), the photo folder and where the sorted folders go, where and
  when the photos were taken, the species list for that place, a few options, then *Begin identification?*.
  The settings panel on the left is gone from the workflow (View > Settings panel brings it back); a line at
  the top shows the folder, place and month, with *Change…*.
* **Type the place freely - spelling mistakes are fine.** "Thatekad" finds Thattekad ("Did you mean ...?"),
  with OpenStreetMap's typo-tolerant search and iNaturalist's places; offline, your earlier places are matched.
* **The month of the trip counts, and so do migrants.** The species list of the place is built from what was
  recorded around it in that month and the months either side (so arriving and leaving migrants are
  included), then what was recorded there at other times (and eBird's list of the district with an eBird
  key), then the country's list as the fallback - and the AI after that. The cloud AI is told the month too.
* **No more continent-wide lists** - they let look-alikes from far away win. Only lists of the place and its
  country are used, always as a hint: strong evidence from the AI still wins, with a note to check.
* **Species index**: the lists of your places and their countries are kept in Vaanam, refreshed once a week
  when it starts, and never deleted.
* **Disk space**: the status bar shows how much space Vaanam uses (click it for the details). The photos of
  each guess downloaded for review are deleted after Finalise; *Tools > Disk space* deletes them (or the
  preview cache) at any time.
* **The main area is a file explorer** with back, forward and up and the path to click: before Identify it
  shows your photo folder and its subfolders, after it the species folders. The filter buttons are now a
  *Show:* dropdown next to the search box.
* A cloud-only AI without its key asks for the key when you press Identify (and only then).

## 0.20.3 - 2026-12-08 - review: photos only, no browser
* **Review shows photos, not a web browser.** Beside the photo you are reviewing, each of the AI's three
  guesses has three photos of that species (from iNaturalist, downloaded once and kept), its English, Tamil
  and scientific names and a *This one* button. Nothing opens or embeds a web browser any more.
* **Click a photo to see it large** (← → for the other photos of that species). **More photos** adds three
  more of a species.
* **Type a name and press 🔎**: photos of that species appear as a fourth row, with *File as this species*.
  English or scientific names both work.
* *Wrong species?* for a folder: **See photos** shows the typed species in a small window instead of opening
  your browser.
* Photos of the current photo's guesses load first, each row as soon as its species arrives; then those of
  the next few photos. If you are offline the row says so, and it is tried again with the next photo.

## 0.20.2 - 2026-12-08 - fixes the crashes of 0.20.0 / 0.20.1
* **Fixed: Vaanam closed suddenly ("Windows fatal exception: access violation")**, often right after a folder
  finished loading or Tamil names / place suggestions / reference photos arrived. Results of background
  jobs were handled in the background thread itself, which redrew the window from the wrong thread. They
  now always go back to the window's thread first. (Found in the error logs Varun sent - thank you.)
* A test on real Windows now checks this on every change, so it cannot come back unnoticed.
* After updating, a crash of an older version is no longer reported again at the first start.
* If you choose not to close a Vaanam that is still running, it is no longer mistaken for a crash later.

## 0.20.1 - 2026-12-08 - Vaanam on GitHub
* Vaanam now lives in a GitHub repository. Every change is tested automatically on Windows and Linux with the
  real window (screenshots included), and releases - the signed installer, the Linux edition and the signed
  zip - are built and published on the repository's Releases page by GitHub itself.
* **About > Check for updates** looks for a newer version on GitHub.
* **About > Report a problem** opens a new GitHub issue with the version and the end of today's error log
  filled in (read it and add what happened before sending).

## 0.20.0 - 2026-12-08 - stability: the photo work runs in its own process
* **New architecture.** The window and the heavy work are now two separate processes. Reading RAW files,
  MegaDetector, BioCLIP on the graphics card, the cloud checks and copying the photos run in a *worker
  process* started for each job; the window only shows photos and your choices. They talk through a pipe
  (log lines, progress, results as they arrive, the finished plan; "stop" the other way).
* **A crash no longer takes Vaanam down.** If the worker dies (graphics driver, CUDA, a damaged RAW, PyTorch),
  the window stays open, nothing you did is lost, and Vaanam offers to **run the job again - on the CPU** if
  the graphics card was the cause. The crash details are in the error log (worker-*.log and
  hard-crashes-worker.log; *Tools > Error logs*).
* **Stop really stops**: the worker stops at the next photo; if it is stuck inside a native library it is
  ended after 20 seconds.
* The graphics card's memory is completely freed after every job, and the window never freezes during one.
* The window keeps its own photos: results from the worker are copied onto them, so the grid, Ctrl+Z, the
  folders and the panels stay as they are.
* Each job now starts with a few seconds of loading (the AI is loaded in the fresh worker).
  *Options > Run the photo work in a separate process* switches back to the old way if ever needed.
* Starting Vaanam with `python -m wildsort` / `-m vaanam` is guarded so the worker never opens a second window.
* Tests: real worker processes - identify, finalise with results merged back, a hard crash (the window side
  reports it), stop, and re-identify.

## 0.19.5 - 2026-12-08 - no more browser crash; error log; three photos per guess
* **Fixed: Vaanam crashed when the review browser opened, and then would not start.** The browser inside
  Vaanam (Chromium / Qt WebEngine, 0.19) runs a GPU-accelerated engine with its own helper processes; on some
  PCs it crashes the whole app, and its leftovers (a stuck Vaanam, QtWebEngineProcess.exe) blocked the next
  start - which, since 0.19, also loaded Chromium every time. It is removed: Vaanam no longer loads it at all.
* **Review: three photos of each guess.** Beside the photo being reviewed, each of the AI's three guesses
  shows three representative photos of that species (iNaturalist, photographer on hover), its English, Tamil
  and scientific names and a *This one* button (or 1 / 2 / 3). Photos download once per species, in the
  background, a few photos ahead. *More on the web* opens your own browser.
* **Error log, always on**: user_data/Error logs, one file per day (kept 60 days) - everything in the
  Activity log, every warning and error, errors in background threads, Qt's warnings, and the Python stack
  of a hard crash (hard-crashes.log). *Tools > Error logs* opens the folder.
* **Safe start**: if Vaanam did not close normally, the next start says so (with the crash details and the
  log folder). If the earlier Vaanam is still running or stuck, it offers to close it, and leftover browser
  helper processes are closed.

## 0.19.4 - 2026-12-08 - the world's species lists inside Vaanam
* **All species lists are kept in the app**: every continent (Africa, Asia, Europe, North America,
  Oceania, South America - birds, mammals, reptiles, amphibians from iNaturalist research-grade sightings),
  eBird's world bird list (with an eBird key) and a combined **world list**.
* **Refreshed once a week**, in the background when Vaanam starts (the bottom line shows its progress; you
  can work meanwhile). *Options > Update species lists now* forces it; *Tools > Species lists* shows each
  list, its size and age. A failed refresh keeps the saved lists.
* **A sort never downloads lists** any more: a place uses its continent's saved list (Thattekad: Asia), and
  with no place - or a place that cannot be found - the world list is the hint. Still only a hint: the AI
  decides, and a species missing from a list can still be identified.
* Lists are written safely (never half-written while a sort reads them).

## 0.19.3 - 2026-12-08 - fixes: stuck at "Reading capture times", desktop shortcut, bottom panel
* **Fixed: stuck at "Reading capture times and GPS".** 0.19.2 looked the place up on iNaturalist again for
  every single photo (several seconds each, with the old message still showing). The species list is now
  built once per run (and the place lookup is remembered on disk), the status line says what it is doing,
  and if the lists cannot be downloaded the AI simply identifies without them - a run never waits on them.
* **Bigger species lists from a place**: Thattekad uses the whole of Asia, Masai Mara Africa, Pantanal
  South America (iNaturalist), together with eBird's list for the whole country (with an eBird key). Still
  only a hint; the AI - and the cloud AI for unsure photos when a key is set - is always the fallback.
* **Fixed: no desktop shortcut.** In setup.bat's PowerShell a comma bound tighter than "+", so the desktop
  and Start-menu paths ran together. Also new: *Options > Create a desktop shortcut*.
* **Bottom of the window**: the Activity log is now a panel docked at the bottom that keeps its height
  while you click around (drag its top edge to resize; Ctrl+L or the Activity button shows / hides it).
  The bottom line is slim and one line high: status, progress bar, **time elapsed and time left**, speed.
  Long messages no longer make it grow.
* **Copyright at the top right** of the window, with "personal, non-commercial use".
* **Licence**: source included, free for personal, non-commercial use (PolyForm Noncommercial 1.0.0) with a
  disclaimer - LICENSE. Every program, library, AI model and data source used is credited with its licence in
  THIRD-PARTY-NOTICES.md (About > Third-party notices); every source file carries the licence line.

## 0.19.2 - 2026-12-08 - back to a place, with suggestions
* **Countries-only is rolled back.** Section 2 is again *Where were they taken?* - one box. Type a place
  (Thattekad, Nagarhole, Kerala...) and matching places appear as you type (iNaturalist); recent places too.
* **Better lists from one place**: birds get the **eBird list of the area around the place** (its district /
  county; with an eBird key) or, without a key, the birds recorded within 50 km of it; other wildlife gets
  the **place's country** list. Both remain a hint: a species not on them can still be identified.
* **Life List map works again**: sightings get the place's coordinates (looked up once if you typed the
  place without picking a suggestion).
* Earlier settings: the typed place from 0.18 / 0.19 is used as the place.

## 0.19.1 - 2026-12-08 - menus, Tamil names, burst counts
* **Menu bar** like any Windows program: File (open folder, Identify F5, Finalise, Undo, trip report, exit),
  Edit (undo a correction, keeper / reject / review / unclear, re-identify), View (folders, photos, loupe,
  compare, back / forward, Activity panel, **Theme: Dark / Light**, text size), Tools (viewer, life list,
  trip report, corrections log), Options (AI, keys, countries, Tamil names, unclear frames, learning,
  logo, more settings) and About (user guide, what's new, start page, about). The keys are shown next to
  each item. The *More* button is gone - everything is in the menus.
* **Tamil names now show up.** They were missing for most species: iNaturalist alone has few Tamil names,
  and 0.18 remembered every "none found". Now Wikidata (Tamil Wikipedia's names) is asked first, then
  every Tamil name iNaturalist has, and earlier "none found" answers are asked again. The Tamil name is
  shown under the English name in the Photo panel, the folder panel, the folder cards, the review guesses
  and the header above a folder's photos - also for unsure photos and for the AI's guesses.
* **Photos and bursts per species**, in plain words: every folder card and the header above a species'
  photos say e.g. "24 photos: 3 bursts + 2 single shots" (a burst = frames shot in a row, counted once).

## 0.19.0 - 2026-12-08 - simpler workflow, panels that fit
* **Fixed: clipped edges.** Since 0.18 the window could be wider than the screen (too many buttons in one
  row), so Windows cut off both sides. Every bar now wraps onto a second line when narrow, panels shrink
  (text wraps or scrolls, never cut), and horizontal scroll bars are no longer hidden.
* **Every panel resizes**: drag the bars between the left, centre and right panels, and above the Activity
  panel (which now opens at a sensible height). Sizes are remembered. Same gaps everywhere.
* **Workflow in four steps** (bar under the top bar): 1 Identify > 2 Check species folders > 3 Review unsure >
  4 Finalise. *Apply* is now **Finalise**: it copies the photos and records what you corrected.
* **Folders explorer**: after Identify the main area shows the folders (Needs review, Unclear and rejects,
  Birds, Mammals...) as cards with their best photo - not hundreds of files. Open a group, then a species to
  see its photos. Back / forward / up buttons (Alt+Left / Alt+Right / Alt+Up, Backspace) and a clickable path.
* **Wrong species? for a whole folder**: open a species folder and press *Wrong species? Re-identify* on the
  right: three other species the AI considered (with reference photos), *Ask the AI again* (no location limit),
  or type the name. Every RAW in the folder changes together (and moves, if already finalised).
* **Unclear and rejects**: frames without a clear animal - only a wing, cut off at the edge, a speck, an empty
  branch - go to `_Unclear and rejects` instead of a species folder. Every burst frame gets a quick
  MegaDetector look (not only the keyframes), so the wing frame of a burst no longer joins the species.
* **Review: sorter + browser.** Review shows just two panes: the sorter, and a built-in Chromium browser (with
  an ad blocker) that looks up each guess - photos, iNaturalist, Wikipedia, eBird. **Skip** now works: the
  photo (and its burst) goes to Unclear and rejects and the next one shows. *Later* leaves it unsure for now.
* **Countries only**: choose one or more countries (add more any time). Each country's whole species list
  guides the AI but never restricts it: a bird missing from the list can still be identified (shown with
  "not on the list - please check"). Earlier places are moved to their country automatically.
* Re-identify never fails for want of a species list any more (it simply looks without one).
* **Learns from your corrections**: Finalise writes a corrections log (CSV next to the photos and
  user_data/learning). A mix-up you corrected twice is fixed automatically next time; a species you often
  corrected goes to review unless the AI is very sure. See More > Corrections log.
* **Start page asks for the cloud key**: shown once again in 0.19 - photo folder, countries, AI and the
  Gemini / Claude key on one page.
* Top bar: Identify, Finalise, Stop, Undo, Open folder and *More* (Viewer, Life List, Trip report,
  Corrections log, API keys, settings).

## 0.18.0 - 2026-12-07 - a better window
* **Species gallery** (Y, or *Species* under the grid): one card per species with its best photo cropped to
  the animal, English, Tamil and scientific names and the photo count. Click a card to see its photos.
* **Zoom to subject** (Z, or *Zoom* under the grid): the loupe jumps to the animal found by MegaDetector at
  100 % - one key to check the eye.
* **Compare** (C): 2-4 selected photos (or the frames of a burst) side by side, all zoomed to the animal;
  mark keepers and rejects right there.
* **Drag and drop**: drag photos from the grid onto a species (or _Needs_Review) in the Folders list.
* **Ctrl+Z** takes back corrections one by one (rename, accepted guess, drag, flag, review); works after Apply
  too (the sorted files move back). *Undo* in the top bar still reverses a whole sort.
* **Look-alike reference photos**: when the AI has several guesses, an iNaturalist reference photo of each
  look-alike is shown on its button (downloaded once per species, photographer credited in the tooltip).
  More settings > Appearance to switch off.
* **One-page first start**: photo folder, where you shot, which AI (and its key) on one page.
* **Status line** shows the stage, done / total, speed and time left. The Activity log stays out of the way
  and appears (with a warning sign) only when something went wrong; Ctrl+L shows it any time.
* **Filter bar**: All, Unsure, Birds, Mammals, Best, Rejected. The search box finds Tamil names too.
* **Light theme and text size** (More settings > Appearance): Dark / Light; Small, Normal, Large, Extra large.
* **Life list dashboard**: year lists and trip lists, Tamil names, search in Tamil, a map of your sightings
  (opens in the browser). Species new for your life list get a green NEW badge in the grid.
* **Trip report** (top bar or the summary card): one web page to share - every species with its best photo,
  English / Tamil / scientific names, dates, place and a species table. Self-contained (photos inside).
* Tests: trip report, reference photos (offline too), edit history, progress clock, life-list years / trips /
  map; the main-window session test now also drives the gallery, compare, zoom, drag and drop, Ctrl+Z, trip
  report, first start, life list and light theme.

## 0.17.1 - 2026-12-07
* **Fixed: MegaDetector would not load** with current MegaDetector + PyTorch ("Only one of
  TORCH_FORCE_WEIGHTS_ONLY_LOAD or TORCH_FORCE_NO_WEIGHTS_ONLY_LOAD should be set"), which stopped the model
  download at the end of setup. Vaanam no longer sets that switch; it only asks each MegaDetector load for the
  classic mode (and lifts the other switch during that load). Test added.

## 0.17.0 - 2026-12-07 - adapts to the PC; stacks, review mode, summary; Linux edition
* **Installer checks the PC**: graphics card (and its memory), memory and processor threads are shown with a
  recommendation - Hybrid, or Online only when the PC has less than 8 GB memory or no usable graphics card
  and a modest processor. NVIDIA cards get the matching CUDA build: the newest for RTX 20-series and newer
  (incl. RTX 50), the previous build for older cards (GTX 900 / 10-series) or old drivers.
* **The graphics card is tested before use**: a card that cannot run the AI (e.g. too old for the build) is
  skipped and everything runs on the processor; if it fails during a run, Vaanam reloads the AI on the
  processor and carries on. Graphics memory full: smaller batches automatically.
* **Light mode** on slow PCs (no usable graphics card and 4 threads or less than 12 GB memory): 1 keyframe per
  burst, smaller previews and MegaDetector input - about twice as fast. More settings > Speed > Performance:
  Automatic / Full quality / Light.
* **Burst stacks**: each burst shows as one stacked thumbnail with "x42"; click the badge (or press S) to open
  it. Changes to a closed stack apply to the whole burst. Toggle: *Stack bursts* under the grid.
* **Review mode** (*Review unsure*): the unsure photos one burst at a time, full size - 1/2/3 accept a guess
  (Tamil names shown), type a species, or file as people / landscape / insect / reptile / plant; Space skips,
  Backspace goes back, Esc ends. Works before and after Apply (sorted files move with the decision).
* **Summary card** after every run: photos, bird and mammal species, bursts, photos to review, new life-list
  species, time taken - with *Review unsure* and *Apply now* buttons.
* **Linux edition** (Vaanam-<version>-linux.tar.gz): `install-linux.sh` with the same release check, hardware
  recommendation, folder and type choice; applications-menu entries; `uninstall-linux.sh`. `setup.sh` now
  matches setup.bat step for step (GPU builds, import checks, models).
* Tests: a full main-window session (identify, live folders, stacks, review, summary, apply, corrections) now
  runs in the test suite; hardware fallback and recommendation tests for the app and the installer.

## 0.16.0 - 2026-12-07 - Vanam is now **Vaanam** (வானம், "sky")
* New name **Vaanam** and a **sky-blue** look: new logo (a bird soaring in front of the sun over the
  horizon, sky blue on night blue), blue-tinted panels, sky-blue accent; installer header in the same colours.
  The Logo window keeps the earlier designs (Forest gold / leaf etc.).
* **Tamil names** (தமிழ், in Tamil script) of the birds and mammals are shown in the app - under the English
  name and in the folder list - from eBird's Tamil taxonomy and iNaturalist. Folder names, keywords and
  exports stay English + scientific. Looked up once per species and cached; can be switched off in
  More settings.
* **© 2026 Varun Marimuthu** in the status bar (click it for *About*), in the installer and its file details.
* **Documentation** in `docs/`: USER-GUIDE.md (install, sorting, corrections, tools, help) and ABOUT.md (what
  the app is for, created by Varun Marimuthu, built with AI assistance from Claude Opus 5.5 by Anthropic).
* Updating keeps everything: installations called WildSort or Vanam are found (update in place or copy
  settings, life list and models), their old Apps entry and shortcuts are replaced, and their
  "Vanam Sorted" / "_Vanam logs" folders still work with Undo and are never re-scanned.
* Audit: static checks (ruff, mypy, go vet) clean of real errors; uninstall now removes the right old
  entries (a WildSort entry check had been renamed by mistake); Pillow resampling constants updated for
  newer Pillow versions.

## 0.15.1 - 2026-12-07
* **Fixed: the app packages were skipped during installation** (BioCLIP, PySide6 and the rest), so the model
  download failed with "No module named 'bioclip'". A Python line in setup.bat contained "!", which Windows'
  batch processor silently removed. Rewritten without it; a test now guards against it.
* Setup now checks that Vanam's packages (and, for Hybrid, PyTorch + BioCLIP) really import, and stops
  with a clear ERROR instead of reporting "Done"; a failed model download is reported as well.

## 0.15.0 - 2026-12-07 - signed Windows installer
* **Vanam-Setup.exe**: a native Windows installer (no PowerShell window), Authenticode-signed by "Vanam".
  It verifies the signed release inside itself, lets you pick the **drive** (free space shown) and **folder**
  (or Browse), and offers **Hybrid** or **Online only**. Python and every package download inside the setup
  window with a **progress bar and live log**; Cancel stops cleanly and Install again resumes. Detects an
  earlier WildSort / Vanam installation: update it in place, or copy its settings, life list and AI models.
* Installation types are now Hybrid and Online only (an existing offline-only installation keeps working).
* Vanam shows the installation type in the top bar; in an Online installation everything that needs the
  offline AI (offline / Smart Hybrid engines, MegaDetector, focus check, species-list filter, cloud fallback)
  is greyed out, with *Install offline AI* to add it.
* Code audit: unused imports removed, dead variables cleaned up; app and installer checked with ruff
  (no undefined names), go vet and both test suites.

## 0.14.1 - 2026-12-07
* RAW+JPEG: photos are identified from the **RAW** again (fastest). The JPEG shot with the RAW is used only
  for the **cloud check** (Smart Hybrid / cloud fallback: more detail for the second opinion) and as a
  **fallback when a RAW cannot be read**. Option: "Cloud check uses the JPEG shot with the RAW" (on).
  JPEGs are still never shown, copied or sorted.

## 0.14.0 - 2026-12-07 - simpler window, live folders, corrections after sorting
* **Simpler left panel** in four steps - 1 Photos, 2 Where were they taken?, 3 Identify, 4 Output - with each
  label above its field. It sizes itself to its contents, so nothing is clipped and Browse is always reachable.
  Advanced switches (MegaDetector, bursts, keyframes, cloud fallback, photo GPS) moved to More settings.
* **Mouse wheel scrolls the panel** and no longer changes drop-downs or number boxes by accident.
* **RAW+JPEG**: the JPEG shot with each RAW is used to identify it (never shown, copied or sorted); photos
  without a JPEG use the RAW. On by default ("Use the JPEG shot with each RAW to identify").
* **Photo GPS is ignored**: the place you type is used for species lists, the AI hint and the life list
  (switch back in More settings if you want GPS).
* **Workflow**: bursts are grouped from the capture times first, then identified burst after burst; the
  **folders fill in live** while it runs (whole bursts as soon as their keyframes agree).
* **Progress bar with percentage** at the bottom.
* **Click a folder** on the right to see its photos - before and after sorting.
* **Rename species...** (all photos of a folder, searchable name list) and **Re-identify with AI...**
  (folder or selected photos): same area, **whole state**, **whole country** or no list, with the offline or
  cloud AI. After Apply, corrections move the sorted files, rewrite their keywords and life-list entries,
  and are logged so Undo reverses them.
* Top bar: Library / Identify / Review / Sort labels and the Sort now button removed; Preview is now **Identify**.
* Guesses show the scientific name on a second line instead of cutting it off; the status line wraps.

## 0.13.1 - 2026-12-07 - fixes from the first big shoot (2,751 Z8 RAWs)
* **MegaDetector works again with PyTorch 2.6+** ("Can not safely load weights when explicit pickle_module is
  specified"): Microsoft's official MegaDetector weights are loaded the classic way. Subject crops are back,
  which makes species recognition of small / distant animals much more accurate.
* **Cloud second opinion that never answered** (Smart Hybrid: "the cloud identified 0 of 60"):
  * rate limits are honoured (Gemini's retry delay, all workers pause together) instead of failing;
  * a used-up daily quota, a rejected key / model, or 8 failures in a row with no answer stop the cloud for the
    rest of the run straight away - no more 25 minutes of waiting;
  * the Log now says why: "Gemini: no answer for N photos - <reason>. First error: ...".
* **Nikon HE / HE* NEF previews read 10-20x less data**: the preview is located through the file's TIFF
  directories and only it is read (a few MB), instead of reading the whole 25-60 MB file twice. Works for all
  TIFF-based RAWs LibRaw cannot open.
* Speed report: a sensible tip when Smart Hybrid's cloud calls are slow (rate limits), instead of "use Smart Hybrid".

## 0.13.0 - 2026-12-07 - WildSort is now **Vanam**
* New name and branding: Vanam ("forest") logo - three trees and a bird in flight, gold on forest green -
  used for the window, taskbar, shortcuts, Settings > Apps, installer; gold accent colour (switch off under
  Logo and app icon). `python -m vanam` works as well as `python -m wildsort`.
* **Install manager** (`Install Vanam.bat`): choose the install folder with Browse (free space shown),
  the installation type, desktop shortcut, model download and private Python; detects an earlier WildSort /
  Vanam installation and updates it in place or copies its settings, life list and AI models to a new folder.
* **Three installation types**: Hybrid (offline + cloud, recommended), **Offline only** (new: cloud AI
  switched off, nothing is sent anywhere; *Turn on cloud AI* later in the app) and Online only.
* **Signed release**: every file is listed with its SHA-256 in `installer/release.manifest`, signed with the
  Vanam release key (RSA-3072); the installer refuses a damaged or altered download. The zip's own SHA-256 is
  published next to it.
* Sorted folder is now "Vanam Sorted" and logs "_Vanam logs"; folders from WildSort are still found by Undo
  and never re-scanned. Old WildSort shortcuts / Apps entry are replaced when updating in place.
* Setup no longer shows harmless Hugging Face / PyTorch warnings.

## 0.12.0 - 2026-12-07 - your own logo
* **Logo and app icon** (click the logo in the top bar, or Settings > Appearance): 8 built-in designs
  (feather, bird in flight, owl, pugmark, lens aperture, leaf, bird in the lens, your initials) or **your own
  picture** (PNG, JPG, ICO, ...); 8 colour schemes or your own two colours; rounded square, circle, soft
  square or no background. Live preview at title-bar and taskbar sizes.
* The chosen logo is used everywhere: window and taskbar icon (WildSort now has its own taskbar button
  instead of Python's), top bar, viewer, Desktop and Start-menu shortcuts and Windows Settings > Apps.
* Optional: your own name in the top bar / window title, and the logo colour for buttons and highlights.
* `python -m wildsort make-icon` rebuilds the icon file from the settings.

## 0.11.1 - 2026-12-07
* Preview cache: 4 GB by default; when that is reached the cache **resets** (empties and starts again) - or,
  if you prefer, only the oldest previews are removed (Settings > Speed > "When the limit is reached").
  The limit can be raised up to 1000 GB; Settings shows the cache folder and the free space on that drive.
  The check runs at start-up and after a run, never in the middle of one.

## 0.11.0 - 2026-12-07 - speed
* **Graphics cards used fully.** NVIDIA: half-precision (FP16) AI on the tensor cores, TF32 maths, cuDNN
  autotuning, batch size chosen from graphics memory (8-64 photos). **Intel Arc and Core Ultra graphics**
  (integrated "Intel Arc Graphics" and Arc cards) are now used through PyTorch's Intel GPU (XPU) build - the
  installer detects them and installs that build. Apple: MPS as before. If a model rejects half precision,
  WildSort switches it back to full precision by itself.
* **CPU and GPU work at the same time**: while the graphics card identifies one batch, CPU threads read and
  decode the next batch and run MegaDetector on it.
* **Each RAW is decoded once**: a shared preview cache (on the WildSort drive, 4 GB by default, oldest
  trimmed first) feeds the burst check, species AI, focus check, grid thumbnails and the viewer. A second
  Preview of the same folder is several times faster. Capture time and GPS are cached too.
* **Focus check much faster**: uses the cached preview when the subject is big enough and reads full
  resolution only for small, distant subjects; crops are measured in parallel.
* Images are reduced to the size each model actually uses before being handed over (less CPU time).
* MegaDetector input size: 1280 on NVIDIA (finds small birds), 960 elsewhere (faster on CPU / Intel).
* Fixed: a RAW without GPS had its preview read again for every run.
* **Speed report** after every Preview / Sort (in the Log): seconds per photo, time per stage, the slowest
  step and what to do about it. **`WildSort benchmark <folder>`** measures your PC without sorting anything.
* Settings > **Speed**: AI precision, batch size, MegaDetector size, CPU threads, preview cache size /
  Clear preview cache, full-resolution focus check.

## 0.10.0 - 2026-12-07
* **Fast RAW viewer** (top bar *Viewer* or **V** on a photo; Start menu *WildSort Viewer*; `python -m wildsort view`):
  embedded preview at screen size, next / previous pre-loaded, 100% zoom with panning and a navigator
  (full-resolution loaded only when you zoom), EXIF panel (camera, lens, shutter, aperture, ISO, focal length,
  date, GPS), histogram with clipping warnings, filmstrip, full screen.
* **All RAW formats**: complete LibRaw extension list (50+), user-addable extensions, and a built-in fallback
  that takes the embedded preview straight from the file when LibRaw cannot open it - so e.g. Nikon
  High Efficiency (HE / HE*) NEF from the Z8 / Z9 / Zf / Z6III preview, identify and sort. Video RAW (BRAW, R3D)
  is not a still photo and is ignored.
* **Automatic cloud fallback** for the offline engine (on by default, only when a Gemini / Claude key is set;
  otherwise ignored): photos the offline AI fails on or is unsure about get a cloud second opinion; if the
  offline AI is not installed or will not start, the cloud does the whole job. An offline-AI failure on one
  photo now goes to _Needs_Review (it is not an unreadable file).
* **Two installation types**: *Full* (offline AI + cloud, ~12 GB) or *Online only* (cloud AI, ~0.6 GB).
  Online only: offline engines, MegaDetector, the focus check and "only species found there" are shown greyed
  out; the welcome screen asks for a cloud key. Add the offline AI later with **Recognition > Install offline
  AI** (or `setup.bat --add-offline`). Updates keep the chosen type.

## 0.9.0 - 2026-12-07
* **Life list** (optional; Output > "Add sightings to my life list"): every species you photograph is recorded
  with date, time, GPS (or the chosen park / area) and the photo. **Life List** button in the top bar: species in
  the order first seen, where first seen, days seen, photos; filter by group; search; open the photos;
  save as CSV. Undo last sort also removes that run's sightings.
* **Export to eBird**: bird sightings are grouped into one checklist per date and place; you enter how many of
  each bird you saw (0 = present, "X"), can rename places, and WildSort writes an eBird Record Format file
  (Incidental protocol, no header row, split under eBird's 1 MB limit, state code looked up from GPS when an eBird
  key is set) for eBird > Submit > Import Data. Exported sightings are remembered, so the next export only has new ones.
* Code review fixes:
  - capture time / GPS are now always read (they were skipped when bursts and GPS were both off);
  - one unreadable frame no longer stops WildSort picking the sharpest keyframes of a burst;
  - a RAW deleted between Preview and Apply is skipped (its sidecar is never treated as the photo);
  - two runs in the same second no longer share an undo log;
  - the optional "nothing detected -> Landscapes" rule no longer overrides a confidently identified animal;
  - an unusable cloud reply sends that one photo to review instead of stopping the run;
  - editing your own species list takes effect without restarting the app;
  - the activity log file is capped at 5 MB; unused imports removed.

## 0.8.0 - 2026-12-07
* **Every species folder carries the scientific name**: a name book (eBird taxonomy, cached iNaturalist / eBird
  checklists, your CSV list) fills in a missing scientific or common name - also for cloud answers and names you
  type on the review screen - and normalises spelling, so the same species always lands in one folder.
  Folder style selectable in More settings: "Indian Grey Hornbill (Ocyceros birostris)" (default),
  "Ocyceros birostris (Indian Grey Hornbill)", "Indian Grey Hornbill - Ocyceros birostris", or scientific only.
  Keywords always include both names.
* **Smart Hybrid Fallback**: runs 100% local on the whole shoot first, then sends only the unsure
  (_Needs_Review) keyframes to the cloud - as MegaDetector crops, with the local top-3 as hints - and reports
  "N sent to cloud (x%), M resolved". Optional per-run limit (animal photos and near-misses go first);
  a cloud failure (no key, no internet) never stops the run; cloud and local guesses are merged in the top 3.

## 0.7.0 - 2026-12-07  (code audit fixes)
* **Copy is now the default** (audit 1.3 FAIL): originals are never moved, renamed or edited; keywords are written
  into the copies' sidecars. Output > Files: Copy / Move / Leave in place (keywords only) - with or without .xmp
  keywords (audit 5.2). Free-space check before copying; re-runs skip photos already copied; Undo deletes only
  copies it can verify against an existing original.
* Review folder renamed **`_Needs_Review`** (audit 1.4); old "Needs Review" folders are still recognised.
* Optional strict rule "nothing detected -> Landscapes", insects/flowers exempt (audit 2.4), in More settings.
* **Regional CSV lists** `common_name,scientific_name,category` (audit 2.5); checklist common names (CSV / eBird)
  are used for folder names.
* **Top-3 guesses** from both engines (audit 3.1); cloud engines now return up to 2 alternatives; CSV report column.
* **Quick-accept buttons** for the top-3 guesses on the review screen, keys 1/2/3 (audit 6.2).
* Burst grouping falls back to file time when a RAW has no EXIF capture time (audit 4).
* Focus check measures sharpness **strictly inside MegaDetector's box**; photos without a box are not rated;
  the check is skipped with a message if MegaDetector is off (audit 6.1).
* rawpy fallback for Windows paths LibRaw cannot open, e.g. non-ASCII folder names (audit 7.2).
* Optional **MegaDetector V6** backend (Microsoft PytorchWildlife): `setup.bat --md6`, then choose MDV6 in
  More settings (audit 2.2). MDv5A stays the default.
* setup.bat runs `pip check` and reports package conflicts (audit 7.1).

## 0.6.0 - 2026-12-07
* **Welcome screen on first start** asking (once) for the eBird key and the Gemini / Claude API keys, with
  "Get a key" links, a *Test keys* button and an option to use Hybrid recognition when a cloud key is given.
  Keys are changed later only via the new **API keys** button (top bar and checklist panel) - no key fields
  scattered around the window any more.
* **Focus check is off by default** and is switched on in *More settings*.
* When on, each bird/mammal species folder gets **two subfolders: Sharp and Culled** (names can be changed),
  or choose "tag only" to keep photos in the species folder and mark Sharp / Culled in the .xmp.
  Manual flags: P = sharp, X = culled; without the focus check they only tag, they never create subfolders.
* Older "Rejects" folders are still recognised (review screen, keywords, undo).
* CLI: `--cull` turns the focus check on for one run.

## 0.5.0 - 2026-12-07
* **Mammal checklists**: the Species checklists panel now downloads mammals (plus reptiles and amphibians)
  from iNaturalist for the same area as the eBird bird list - rough area presets, country, state, district,
  or within 30 km of a chosen national park / hotspot. The offline BioCLIP 2 engine then only picks mammals
  recorded there (no more African or American look-alikes for an Indian deer or cat).
* Works without an eBird key too (rough areas): birds then also come from iNaturalist.
* The "where were these taken?" prompt sets up both bird and mammal lists.
* Panel shows counts, e.g. "512 birds (eBird), 148 mammals, 210 reptiles & amphibians".

## 0.4.0 - 2026-12-07
* **Sorted files go into a new folder**: by default `<RAW folder>\WildSort Sorted\Birds\...` instead of next to
  the RAW files (choose another place under Source > Sorted into; set `output_subfolder` to "" for the old
  behaviour). Re-runs never re-scan the sorted folder; Undo and "Open sorted folder" find it automatically.
* **New Lightroom-style interface** (dark theme):
  - top bar with Library / Identify / Review / Sort stages and the main actions;
  - left panel with collapsible Source, Recognition, Location, Output and eBird sections;
  - thumbnail grid of the RAW files as soon as a folder is chosen (embedded previews, loaded in the background),
    with status dot, species, confidence, burst / best-of-burst / reject badges and a size slider;
  - Loupe view (E / Enter / double-click) with the detected subject boxed; Left/Right to step through;
  - Filter chips (All, Review, Rejects, Best, Low conf., From burst, Edited) and a species/file search box;
  - right panel: photo info (species, confidence bar, reason, capture time, GPS, burst, focus), Assign
    (folder picker, P keeper / X reject / R review - flags step to the next photo in Loupe), and a Folders
    list with counts that filters the grid;
  - status bar with progress and summary; Activity log drawer.

## 0.3.1 - 2026-12-07
* Fix: starting from the desktop shortcut (no console window) crashed the first model download with
  "'NoneType' object has no attribute 'write'". Output now goes to user_data/logs/wildsort.log.
* Clearer message that the first offline-model download (~5 GB) can take a while.

## 0.3.0 - 2026-12-07
* **Installer** (`install.bat`): choose the drive/folder (non-C: drive suggested), optional private Python on that
  drive, pip cache and temp files kept on that drive, Desktop + Start-menu shortcuts, entry in Settings > Apps.
  Running it from a newer zip updates the existing installation.
* **Uninstall**: Settings > Apps, Start menu, or `uninstall.bat`; optionally keeps settings and AI models.
* **eBird checklists** for the offline BioCLIP 2 engine: bottom panel with rough-area presets and
  country > state > district > national park / hotspot pickers; GPS in photos picks the state automatically;
  asks at the start when photos have no GPS and no area is set; cached for offline use. Merged with iNaturalist
  lists for mammals, reptiles and amphibians.
* **Review screen**: photo preview with the detected subject boxed, change destination for one or many photos,
  mark keeper/reject, send to review, filters (Needs Review, rejects, low confidence, from burst, changed by me).
* CLI: `--ebird IN-KA`.

## 0.2.0 - 2026-12-06
* **MegaDetector**: finds animals, people and vehicles; species are identified from a close-up crop of the subject;
  frames with a detected animal are never filed as landscapes; people/vehicles detected directly.
* **Burst keyframes**: bursts = frames within 2 s; only the 2 sharpest frames per burst are identified and the label
  is applied to the whole burst. Bursts whose keyframes disagree are checked frame by frame.
* **Location-aware filtering**: region text and/or EXIF GPS -> iNaturalist species checklist (cached for offline use);
  offline engine restricts birds, mammals, reptiles and amphibians to it; cloud engines get the location.
* **XMP keywords**: species written to .xmp sidecars (dc:subject + lr:hierarchicalSubject), merged into existing
  sidecars; "tag only" mode keeps your folders; optional colour label for rejects; fully undoable.
* **Focus culling**: subject sharpness per bird/mammal frame; rejects relative to burst and species folder go to a
  Rejects subfolder (or are only tagged); best frame of each burst tagged.
* CSV report adds GPS, focus, sharpness and "identified by AI / from burst".
* Burst gap default is now 2 s; preview size 2048 px. New settings appear automatically.
* setup.bat restores the NVIDIA PyTorch build if another package replaced it.

## 0.1.0 - 2026-12-06
First version.
* Sorts RAW files from any camera brand (LibRaw: NEF, CR2/CR3, ARW, RAF, ORF, RW2, PEF, DNG and ~30 more); JPEG/HEIF ignored.
* Folders: Birds/<species>, Mammals/<species>, Other Nature/<group>, Not Wildlife/<People|Landscapes|Trees|Other>, Needs Review.
* Engines: Offline (BioCLIP 2 + CLIP scene check), Gemini, Claude, and Hybrid (offline first, cloud for unsure photos).
* Burst grouping by capture time; unsure frames follow a confident burst majority.
* Sidecars (.xmp etc.) move with their RAW; optional RAW+JPEG pairing.
* Preview before moving, Undo last sort, CSV report per run.
* Windows desktop app (PySide6) + command line; setup.bat / update.bat in-place updates; macOS/Linux scripts.
