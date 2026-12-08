# Vaanam user guide

Vaanam (வானம், *sky*) sorts wildlife RAW photos into species folders. Created by Varun Marimuthu -
© 2026 Varun Marimuthu. See [ABOUT.md](ABOUT.md) for what the app is for and how it was made.

## 1. Install

1. Run **Vaanam-Setup.exe**. Windows may say "Windows protected your PC" (the installer is signed with
   Vaanam's own certificate, not a commercial one): **More info > Run anyway**.
2. The installer checks its own signed file list, then asks:
   * **Install to** - choose the **drive** (free space is shown) and the **folder**, or press *Browse*.
     Everything, including a private copy of Python, goes into that folder.
   * **Installation type** - **Hybrid** (recommended, about 12 GB): AI on your computer plus the cloud AI for
     unsure photos when you add a key. **Online only** (about 0.6 GB): cloud AI only.
   * **Options** - download the AI models now, desktop shortcut, bring settings / life list / models from an
     earlier installation (WildSort or Vanam).
3. **Install** shows the downloads with a progress bar and a log. Then **Start Vaanam**.

Uninstall: Windows Settings > Apps > Vaanam (you can keep your settings and AI models).

**Linux:** unpack *Vaanam-<version>-linux.tar.gz* and run `./install-linux.sh` - the same checks and choices in
a terminal; Vaanam then appears in the applications menu. Uninstall with `uninstall-linux.sh` in the
install folder.

**Slower computers:** the installer shows your graphics card, memory and processor and recommends Hybrid or
Online only. On a PC without a graphics card the AI can use and with a modest processor, Vaanam switches to
*light mode* by itself (1 keyframe per burst, smaller previews - about twice as fast); if the graphics card
fails, it continues on the processor. More settings > Speed > Performance lets you choose.

## 2. First start

One page asks for what Vaanam needs: your **photo folder**, **where you shot** (suggestions appear as you type), **which AI**, and
the **cloud AI key** (Gemini - free - or Claude; optional, but it gives unsure photos a second opinion).
The eBird key (free) adds official bird lists and more Tamil names. Change keys any time: *More > API keys*.

## 3. Sorting a shoot - four steps

The bar under the top bar shows where you are: **1 Identify > 2 Check species folders > 3 Review unsure >
4 Finalise.** Every panel can be resized by dragging the bars between them (also the one above the
Activity panel); Vaanam remembers the sizes.

The left panel:

1. **Photos** - your RAW folder, and where the sorted folders go (default: *Vaanam Sorted* inside it).
2. **Where were they taken?** - type the place (e.g. *Thattekad*); matching places appear as you type.
   Vaanam uses the **whole continent's** species list for it (Thattekad: Asia; Masai Mara: Africa;
   Pantanal: South America), plus eBird's list for the whole country (with an eBird key). The lists are
   large on purpose and only guide the AI - a species missing from them can still be identified. With no
   place, the world list is used. Vaanam keeps every continent's list and the world list inside the app
   and refreshes them **once a week** in the background when it starts (*Tools > Species lists*;
   *Options > Update species lists now*), so a sort never waits for a download. The GPS stored in photos
   is not used.
3. **Identify** - *This PC*, *This PC + cloud for unsure photos*, *Gemini* or *Claude*, and the cloud key.
4. **Output** - Copy (originals untouched), Move, or Keywords only; Lightroom keywords; life list.

**1 Identify.** Vaanam groups the bursts by capture time, identifies them one after another, and gives every
burst frame a quick look for a clear animal. Frames with only a wing, an animal cut off at the edge, a speck
or nothing at all go to **Unclear and rejects**. The folders appear as cards while it works.

**2 Check species folders.** The main area is a folder explorer: Needs review, Unclear and rejects, Birds,
Mammals... each with its best photo. Open a group, then a species to see its photos. Use the arrows (or
Alt+Left / Alt+Right / Backspace) to go back, forward and up. If a folder is the wrong species, press
**Wrong species? Re-identify** on the right: pick one of three species the AI also considered (with
reference photos; *See photos* shows photos of a typed name), press *Ask the AI again* (it looks without any location limit), or type the name. All
photos in the folder change together.
Every folder card, and the line above a species' photos, says how many photos and bursts it has, e.g.
"24 photos: 3 bursts + 2 single shots" (a burst is a run of frames shot together). *None - move all to Unclear and rejects* sets a whole folder aside.

**3 Review unsure.** Only two panes: the photo with the sorter controls on the left, and on the right the
AI's three guesses, each with **three representative photos** of that species, its English, Tamil and
scientific names and a *This one* button. Click a photo to see it large (← → for the others);
*More photos* adds three more. 1 / 2 / 3 accept a guess, or type a name and press Enter; the 🔎 next to
the name shows photos of the typed species as a fourth row, with *File as this species*. Everything is shown
inside Vaanam - no web browser. Photos come from iNaturalist and are downloaded once per species. **Skip** (Space) sends the photo and its burst to
Unclear and rejects and shows the next one; *Later* leaves it unsure for now; Esc ends the review.

**4 Finalise.** Copies (or moves) the photos into the folders and writes the **corrections log**: what the
AI said and what you chose. Vaanam learns from it - a mix-up you corrected twice is fixed automatically on
the next shoots, and a species you often corrected goes to review unless the AI is very sure (*More >
Corrections log* shows it all; *Forget everything* starts again). Corrections after Finalise still move
the sorted files; **Undo** reverses the whole sort.

Also:

* the right panel's **Photo** and **Assign** sections fix single photos: the AI's top guesses (1 / 2 / 3),
  the folder box, P keeper, X reject, R review, U unclear;
* **drag** photos from the grid onto a species in the Folders list;
* **Ctrl+Z** takes back your last correction (again and again);
* bursts show as **stacks** (click the badge or press S to open one);
* **Zoom** (Z) shows the animal at 100 % in the loupe; **Compare** (C) puts 2-4 photos side by side;
* the filter bar: All, Unsure, Birds, Mammals, Best, Rejected; the search box also finds Tamil names;
* species new for your life list have a green **NEW** badge;
* the bottom line shows the stage, done / total, speed and time left; the Activity panel opens when
  something went wrong (Ctrl+L any time).

Tamil names (தமிழ்) appear under the English name and in the folder list. They come from eBird and
iNaturalist and are looked up once per species (internet needed the first time). Switch them off in
More settings.

## 4. Other tools

* The **menu bar** - File, Edit, View, Tools, Options, About - has everything, with the keys shown next to
  each item. *View > Theme* switches between Dark and Light; *View > Text size* makes the text bigger.
* **Viewer** (V) - fast full-screen RAW viewer with 100% zoom, EXIF and histogram.
* **Life List** - every species you have photographed, where and when; year and trip lists; a map of your
  sightings; export to eBird.
* **Trip report** - a web page of the shoot to share: each species with its best photo and names.
* **Light theme / text size** - More settings > Appearance.
* **Logo** - click the logo at the top left to change the logo and colours.
* **benchmark.bat** - measures where the time goes on your computer.
* **More settings** - confidence levels, bursts, MegaDetector, focus check, speed, preview cache, Tamil names.

## 5. Help

* Nothing identified / everything in review: check the place name (step 2) and that the AI models
  downloaded (Activity log at the bottom right).
* Cloud AI answers nothing: press **API keys > Test keys**; free Gemini keys allow only a few photos a minute.
* Slow: keep the photos on an internal SSD; run benchmark.bat.

## Error log

Vaanam keeps an error log all the time: *Tools > Error logs* opens the folder (one file per day, kept 60
days; hard-crashes.log has the details of any crash). If Vaanam did not close normally, the next start
tells you. Send the newest file when you report a problem.

