# Vaanam roadmap

Sources: [G] = the earlier Gemini plan (V6-V20), [C] = earlier Claude suggestions, [new] = added now.

## Already done (0.1 - 0.12)
* Sorting into species / Other Nature / Not Wildlife / _Needs_Review; JPEGs ignored; all RAW formats (0.1, 0.10)
* MegaDetector, burst keyframes, location filter, XMP keywords, focus culling Sharp/Culled (0.2, 0.6)
* Installer on a non-C: drive, uninstall, eBird + iNaturalist checklists, Lightroom-style app (0.3 - 0.5)
* Copy mode by default, scientific names, **Smart Hybrid** [G V9] (0.7, 0.8)
* Life list + eBird Record Format export [part of G V14] (0.9)
* Fast RAW viewer, online-only install, automatic cloud fallback (0.10)
* GPU/CPU speed: FP16 on NVIDIA and Intel Arc, batched + pipelined AI, preview cache, benchmark
  [part of G V18] (0.11)
* Native desktop app with keyboard review [G V19 - done with PySide6, no Tauri rewrite needed];
  undo journal for every run [G V20] (0.4, 0.7)
* Own logo and app icon (0.12)

## Phase 2 - Culling, optics and sequences
* **0.13 Metadata and exposure audit** - ExifTool batch reading; Nikon/Canon/Sony AF point (MegaDetector box
  otherwise); slow-shutter and high-ISO flags [G V6]. Blown highlights / crushed shadows, cut-off wingtips,
  tails, antlers; focus-bracket, HDR and panorama sets kept together [G V7].
* **0.14 Best frame picking** - eye visibility, catchlight, head angle on sharp keepers; behaviour tags
  (in flight, perched, feeding/prey, courtship, portrait); Peak-action BIF picker auto-stars the top 1-2
  [G V8]. Compare view 2-up / 4-up; star ratings and colour labels in XMP [C].
* **0.15 Duplicates and thinning** - "keep best N per species per day", near-duplicates across shoots [C];
  perceptual duplicate finder across drives [G V20].

## Done in 0.19 (workflow)
Four-step workflow with Finalise, folders explorer with back / forward, whole-folder "Wrong species?" with
three alternatives, Unclear and rejects (every burst frame checked), review beside photos of each guess
(0.20.3: photos only, no browser), lists of the place and month with the country as fallback (0.21), learning from corrections, resizable panels that never clip.

## Done in 0.18 (window)
Species gallery, compare 2-up / 4-up, zoom to subject, drag and drop, Ctrl+Z, look-alike reference photos,
one-page first start, status line with time left, simpler filters and Tamil search, light theme and text
size, life-list year / trip lists and map, NEW badges, trip report HTML. (From 0.14, 0.20 and 0.21 below.)

## Phase 3 - Smarter AI
* **0.16 Learns from you** - every confirmed / corrected photo's BioCLIP vector stored locally (SQLite +
  FAISS); k-NN blended with BioCLIP [G V10]; per-species thresholds tuned from corrections [C].
* **0.17 Hard cases** - season-aware IDs from eBird frequencies; look-alike warnings; every animal in a
  frame identified [C]; two species in one frame stored once with hard links in both folders [G V12].
* **0.18 Finer detail** - sex / age / breeding plumage keywords; BirdNET on field audio within +/-60 s of
  each photo; plugins for reptiles, amphibians, butterflies, dragonflies, spiders, flora [G V11].

## Phase 4 - Archive and citizen science
* **0.19 Catalog and search** - local catalog of all shoots; plain-English search ("kingfisher with fish",
  "golden hour leopard") [G V13].
* **0.20 Life-list dashboard** - sightings map, lifer / first-of-year alerts, year / trip / region lists,
  keeper rate per lens and body [G V14, C]; place keywords from GPS (Location: Kabini) and nearest
  eBird hotspot [G V14, C]; hide exact GPS of sensitive species [C].
* **0.21 Exports** - counts pre-filled from detections, iNaturalist CSV for non-birds [G V14, C];
  trip report HTML / PDF [C].

## Phase 5 - Post-processing and DAM
* **0.22 Edit-ready sidecars** - Lightroom crop with room in front of the gaze; "Needs: AI-Denoise" tag
  [G V15]; keywords inside DNG files [C].
* **0.23 Catalog hooks and delivery** - Lightroom Classic, Capture One, digiKam, Photo Mechanic (labels,
  stars, keyword trees) [G V16, C]; one-click resized, sharpened, watermarked JPEGs of 4-5 star keepers [G V16].

## Phase 6 - Workflow, speed and reliability
* **0.24 Card ingest** - card detected on insert, copied to main SSD + backup drive with xxHash check,
  then sorted automatically [G V17, C]; watch folder [G V19, C]; folder queue; resume after a stop [C].
* **0.25 More speed** - ONNX FP16 / TensorRT on NVIDIA; DirectML for AMD and older Intel graphics [G V18, C].
* **0.26 Polish** - profile sync between desktop and travel laptop [G V20]; check for updates; signed
  installer; macOS app / Linux AppImage; Tamil, Hindi, Malayalam names; diagnostic report [C].
