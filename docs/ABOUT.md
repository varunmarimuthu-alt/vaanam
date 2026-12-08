# About Vaanam

**Vaanam** (வானம் - *sky* in Tamil) is a desktop app for wildlife photographers who shoot in RAW.

**Created by Varun Marimuthu.**  
© 2026 Varun Marimuthu. All rights reserved.

## What the app is for

A day in the field easily produces thousands of RAW frames - long bursts of birds in flight, the same
leopard from fifty angles, a few landscapes, people at the jeep. Sorting them by hand takes hours. Vaanam does
the first pass for you:

* it reads the RAW files from **any camera brand** (Nikon - including High Efficiency NEF -, Canon, Sony,
  Fujifilm, OM System, Panasonic, Pentax, Leica, DNG and 50+ more), and ignores JPEGs;
* it **groups bursts** from the capture times and identifies the **bird or mammal species** in each one - with
  an AI on your own computer (BioCLIP 2 + Microsoft MegaDetector), a cloud AI (Google Gemini or Anthropic
  Claude), or both (Smart Hybrid: local first, cloud only for the unsure photos);
* it only suggests species that live where you took the photos (eBird and iNaturalist species lists for the
  place you type);
* it **copies** (or moves) the photos into folders - *Birds/Common Kingfisher (Alcedo atthis)*, *Mammals/...*,
  *Other Nature/...*, *Not Wildlife/...*, and *_Needs_Review* for anything it is unsure about - and never
  changes your originals;
* it shows the **Tamil name** (in Tamil script) of each bird and mammal inside the app; folder names stay
  English + scientific so every program can read them;
* optionally it checks **focus** (Sharp / Culled), writes **keywords** for Lightroom / Capture One, and keeps
  a **life list** you can export to eBird;
* everything can be corrected afterwards: rename a species, or re-identify a folder with a bigger species list
  (whole state / country) - files that were already sorted move with the correction, and Undo reverses it.

## How it was built

Vaanam was designed by Varun Marimuthu and **built with AI assistance**: the code, installer and
documentation were written together with **Claude Opus 5.5** (Anthropic's AI model), working in the Claude
app's agentic workspace (which runs on Claude Code tooling), in an iterative conversation of feature
requests, real-world test runs and fixes. Every release is checked with an automated test suite and a static
code audit before it is signed.

## How it is built (0.20)

Two processes: the **window** (PySide6 / Qt) and a **worker process** for each job (RAW reading, MegaDetector,
BioCLIP, cloud checks, copying), connected by a pipe. A crash in the worker - a graphics-driver or LibRaw
problem - ends only the worker; the window reports it and can run the job again on the CPU. Everything is
logged in user_data/Error logs.

## Licence and disclaimer

Vaanam is free software under the **GNU General Public License v3** (or later): you may use, study,
share and change it; versions you distribute must stay under the GPL, with their source. It comes without
any warranty; the AI's identifications can be wrong. Every third-party program, model and data source is listed, with its
licence, in THIRD-PARTY-NOTICES.md.

## Credits

* **BioCLIP 2** - Imageomics Institute (species recognition on your computer)
* **MegaDetector** - Microsoft AI for Good (finding the animal in the frame)
* **LibRaw / rawpy** - reading RAW files
* **eBird** (Cornell Lab of Ornithology) and **iNaturalist** - species lists and Tamil names
* **PySide6 / Qt** - the app window; **PyTorch** - running the AI on NVIDIA / Intel graphics

Names of products and services belong to their owners. Vaanam is not affiliated with them.
