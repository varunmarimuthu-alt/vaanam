# How Vaanam is updated, version by version

Vaanam is built to grow in small, safe steps. This is the pathway for every new version.

## What never changes between versions (your data)

| Location | Holds | On update |
|---|---|---|
| `user_data\settings.json` | Only the settings you changed | Kept. New settings appear with their default values automatically. |
| `user_data\models\` | Downloaded AI models | Kept. Never re-downloaded unless a version needs a new model. |
| `python\` | Private Python (if chosen at install) | Kept. |
| `.venv\` | Python packages | Kept. `setup.bat` installs only packages whose list changed. |
| `<your photos>\_Vaanam logs\` | Move logs and reports | Kept. Undo works across versions (the log format is versioned). |

## What an update replaces (the app)

`wildsort\` (code), `config\` (shipped defaults), `docs\`, `tests\` and the scripts in the main folder.

## Installing a new version

1. Close Vaanam.
2. Unzip the new version and run its `install.bat` (it finds your installation and offers to update it),
   or drag `Vaanam-x.y.z.zip` onto `update.bat` in your Vaanam folder.
3. It shows `Updating Vaanam 0.1.0 -> 0.2.0`, swaps in the new code, then runs `setup.bat`,
   which skips everything that is already up to date.

If something goes wrong: `setup.bat --force` reinstalls all packages; your settings and models are untouched.
To roll back, run `update.bat` with the previous version's zip.

## Version numbers

`MAJOR.MINOR.PATCH`, e.g. 0.1.0 -> 0.1.1 (fixes) -> 0.2.0 (new features). The current version is in `VERSION`
and in the window title. Every version gets an entry in `CHANGELOG.md`.

## Asking Claude for the next version

Start a chat, attach the current Vaanam zip (or this folder's `wildsort` code), and describe the change,
for example: *"Make Vaanam 0.2.0: add MegaDetector cropping so small distant birds are identified."*
Ask for: the full updated zip, `VERSION` bumped, a `CHANGELOG.md` entry, and tests passing
(`.venv\Scripts\python -m pytest tests -q`). Rules each version keeps:

* New settings go into `DEFAULTS` in `wildsort/settings.py` with a safe default - never rename or repurpose an old key.
* New engines subclass `wildsort/engines/base.py` and return a `Prediction`; routing stays in `categories.decide()`.
* New Python packages go into `requirements.txt` (setup.bat notices the change and installs them).
* Files are only ever moved, never deleted, and every move is written to the log before Undo is offered.

## Where it is heading

See [ROADMAP.md](ROADMAP.md).
