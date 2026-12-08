# Vaanam (c) 2026 Varun Marimuthu - free software under the GNU GPL v3 or later, no warranty (see LICENSE). SPDX-License-Identifier: GPL-3.0-or-later
"""Offline engine: runs entirely on this computer.

Two passes per photo:
  1. Scene check - a CLIP model scores prompts like "a photo of a bird", "a landscape
     photo", "a photo of a person" so people, landscapes and trees can be set aside.
  2. Species - BioCLIP 2 (Imageomics, trained on the Tree of Life) predicts the species
     out of ~950k taxa, with full taxonomy (class tells us bird vs mammal vs insect...).

Models download once (several GB) into user_data/models and are reused after that.
"""
from __future__ import annotations

import os
from ..categories import _CLASS_MAP, Prediction, Taxon, category_from_taxonomy
from ..settings import USER_DIR
from .base import Engine, Job

MODELS_DIR = USER_DIR / "models"
os.environ.setdefault("HF_HOME", str(MODELS_DIR / "huggingface"))
os.environ.setdefault("TORCH_HOME", str(MODELS_DIR / "torch"))

# prompt -> category. Several prompts per category make the scene check steadier.
SCENE_PROMPTS = {
    "a photo of a bird": "bird",
    "a photo of a bird in flight": "bird",
    "a photo of a bird perched on a branch": "bird",
    "a photo of a mammal": "mammal",
    "a photo of a wild animal like a deer, tiger, elephant or monkey": "mammal",
    "a photo of a reptile, snake, lizard, turtle or crocodile": "reptile",
    "a photo of a frog or toad": "amphibian",
    "a photo of a fish": "fish",
    "a photo of an insect": "insect",
    "a photo of a butterfly or moth": "insect",
    "a photo of a dragonfly": "insect",
    "a photo of a spider": "invertebrate",
    "a close-up photo of a flower": "plant",
    "a photo of a mushroom": "fungi",
    "a photo of a person": "person",
    "a photo of a group of people": "person",
    "a selfie": "person",
    "a landscape photo": "landscape",
    "a photo of mountains": "landscape",
    "a photo of a lake or river": "landscape",
    "a photo of the sky and clouds": "landscape",
    "a sunset": "landscape",
    "a photo of a tree": "tree",
    "a photo of a forest": "tree",
    "a photo of a car, jeep or vehicle": "non_wildlife",
    "a photo of a building": "non_wildlife",
    "a blurry out of focus photo": "non_wildlife",
    "a very dark underexposed photo": "non_wildlife",
}


def _pick_device(pref: str) -> str:   # kept for older callers; see accel.setup()
    from .. import accel
    return accel.setup(pref)["device"]


class OfflineEngine(Engine):
    name = "offline"

    def __init__(self, settings: dict, log=print):
        super().__init__(settings, log)
        MODELS_DIR.mkdir(parents=True, exist_ok=True)
        try:
            from bioclip import Rank
            from bioclip.predict import CustomLabelsBinningClassifier, TreeOfLifeClassifier
        except ImportError as e:
            raise RuntimeError("Offline engine not installed. Run setup.bat again.") from e
        self.Rank = Rank
        from .. import accel
        self.acc = accel.setup(settings.get("device", "auto"), settings.get("precision", "auto"), log)
        self.device = self.acc["device"]
        self.batch = self.acc["batch"]           # used by the sorter when batch_size is 'auto'
        log(f"Offline AI on {self.acc['name']}"
            + (" with FP16 mixed precision" if self.acc["amp"] is not None else "")
            + f", batches of {self.batch}.")
        log(f"Loading offline models on {self.device}. The first time this downloads about 5 GB - "
            f"it can take 10-30 minutes with no visible progress; please leave it running.")
        self.tol = TreeOfLifeClassifier(device=self.device)
        if settings.get("scene_model", "clip") == "clip":
            self.scene = CustomLabelsBinningClassifier(
                cls_to_bin=SCENE_PROMPTS, model_str="ViT-B-16",
                pretrained_str="laion2b_s34b_b88k", device=self.device)
        else:
            self.scene = CustomLabelsBinningClassifier(cls_to_bin=SCENE_PROMPTS, device=self.device)
        self._masks: dict[str, list | None] = {}
        self._active = "__none__"
        self._n_labels = None
        log("Offline models ready.")

    @staticmethod
    def _call(fn, *args, **kwargs):
        try:
            return fn(*args, **kwargs)
        except TypeError:  # older pybioclip without the k / batch_size arguments
            kwargs.pop("k", None)
            kwargs.pop("batch_size", None)
            return fn(*args, **kwargs)

    # ------------------------------------------------------------ location filter
    def _label_names(self):
        df = self.tol.get_label_data()
        cols = {c.lower(): c for c in df.columns}
        names = None
        if "species" in cols and df[cols["species"]].astype(str).str.contains(" ").mean() > 0.5:
            names = df[cols["species"]].astype(str)
        elif "genus" in cols and ("species_epithet" in cols or "species" in cols):
            ep = cols.get("species_epithet") or cols["species"]
            names = df[cols["genus"]].astype(str) + " " + df[ep].astype(str)
        klass = df[cols["class"]].astype(str).str.lower() if "class" in cols else None
        if names is not None:
            names = names.str.split().str[:2].str.join(" ").str.lower()
        return df, names, klass

    def _mask(self, checklist):
        if checklist is None:
            return None
        if checklist.key in self._masks:
            return self._masks[checklist.key]
        mask = None
        try:
            df, names, klass = self._label_names()
            self._n_labels = len(df)
            if names is None or klass is None:
                self.log("This BioCLIP version has no usable label table; location filter skipped.")
            else:
                restricted = {c for c, cat in _CLASS_MAP.items() if cat in checklist.categories}
                allowed = names.isin(set(checklist.species))
                matched = int(allowed.sum())
                if matched < max(10, 0.4 * len(checklist)):
                    self.log(f"Only {matched} of {len(checklist)} checklist species match the model's "
                             f"names; location filter skipped for '{checklist.label}'.")
                else:
                    mask = (~klass.isin(restricted) | allowed).tolist()
                    self.log(f"Location filter '{checklist.label}': {matched} species.")
        except Exception as e:
            self.log(f"Location filter unavailable: {e}")
        self._masks[checklist.key] = mask
        return mask

    def _use(self, checklist):
        if not self.settings.get("location_strict", False):
            checklist = None        # broad mode: never a wall - the list only re-weights the guesses (soft_list)
        key = checklist.key if checklist is not None else "__none__"
        mask = self._mask(checklist)
        if mask is None:
            key = "__none__"
        if key == self._active:
            return
        if mask is None:
            if self._n_labels is None:
                self._active = key
                return  # never filtered yet: nothing to reset
            mask = [True] * self._n_labels
        self.tol.apply_filter(mask)
        self._active = key

    # ------------------------------------------------------------ prediction
    def predict(self, jobs: list[Job]):
        out = {j.key: Prediction(engine=self.name) for j in jobs}
        groups: dict[str, list[Job]] = {}
        for j in jobs:
            groups.setdefault(j.checklist.key if j.checklist is not None else "", []).append(j)
        for group in groups.values():
            try:
                self._current_checklist = group[0].checklist
                self._use(group[0].checklist)
                self._predict_group(group, out)
            except Exception as e:
                if len(group) > 1:  # e.g. out of GPU memory: one at a time
                    for j in group:
                        try:
                            self._predict_group([j], out)
                        except Exception as e2:
                            out[j.key].note = f"offline AI failed on this photo ({e2.__class__.__name__})"
                else:
                    out[group[0].key].note = f"offline AI failed on this photo ({e.__class__.__name__})"
        return out

    def _run_models(self, scenes, crops):
        from .. import accel
        with accel.inference(self.acc):
            scene_rows = self._call(self.scene.predict, scenes, k=len(set(SCENE_PROMPTS.values())),
                                    batch_size=self.batch)
            species_rows = self._call(self.tol.predict, crops, self.Rank.SPECIES,
                                      k=5 if self.settings.get("location_strict", False) else 12,
                                      batch_size=self.batch)
        return scene_rows, species_rows

    def _infer(self, scenes, crops):
        """Run both models; adapt instead of failing: smaller batches when graphics memory runs out, full
        precision when a model rejects FP16, and the processor when the graphics card itself fails."""
        for _attempt in range(6):
            try:
                return self._run_models(scenes, crops)
            except RuntimeError as e:
                msg = str(e).lower()
                if "out of memory" in msg and self.batch > 1:
                    self._empty_cache()
                    self.batch = max(1, self.batch // 2)
                    self.log(f"Graphics memory full - continuing with batches of {self.batch}.")
                    continue
                if self.acc.get("amp") is not None:
                    self.log(f"FP16 not supported by this model on {self.acc['name']} ({e.__class__.__name__}); "
                             f"using full precision.")
                    self.acc["amp"] = None
                    continue
                if self.device != "cpu":
                    self._to_cpu(e)
                    continue
                raise
        return self._run_models(scenes, crops)

    def _empty_cache(self):
        try:
            import torch
            if self.device == "cuda":
                torch.cuda.empty_cache()
        except Exception:
            pass

    def _to_cpu(self, error):
        """The graphics card failed during a run: reload the models on the processor and carry on."""
        from .. import accel
        from bioclip.predict import CustomLabelsBinningClassifier, TreeOfLifeClassifier
        import torch
        self.log(f"The graphics card stopped working for the AI ({error.__class__.__name__}: "
                 f"{str(error).splitlines()[0][:120]}) - switching to the processor; this run continues, slower.")
        accel.disable_gpu(torch)
        self.acc = accel.setup("cpu", "fp32", self.log)
        self.device, self.batch = "cpu", self.acc["batch"]
        self.tol = TreeOfLifeClassifier(device="cpu")
        if self.settings.get("scene_model", "clip") == "clip":
            self.scene = CustomLabelsBinningClassifier(cls_to_bin=SCENE_PROMPTS, model_str="ViT-B-16",
                                                       pretrained_str="laion2b_s34b_b88k", device="cpu")
        else:
            self.scene = CustomLabelsBinningClassifier(cls_to_bin=SCENE_PROMPTS, device="cpu")
        self._active, self._masks, self._n_labels = "__none__", {}, None
        self._use(getattr(self, "_current_checklist", None))   # the species list again, on the new models

    def _predict_group(self, jobs: list[Job], out):
        from .. import accel
        keys = [j.key for j in jobs]
        # both models look at 224 px: hand them ~448 px images instead of 2048 px ones (much less CPU resizing)
        scenes = [accel.shrink(j.image, 448) for j in jobs]
        crops = [accel.shrink(j.crop if j.crop is not None else j.image, 448) for j in jobs]
        scene_rows, species_rows = self._infer(scenes, crops)
        for row in scene_rows:
            key = keys[int(row.get("file_name", 0))]
            cat = row.get("classification", "")
            out[key].scene[cat] = out[key].scene.get(cat, 0.0) + float(row.get("score", 0.0))
        for row in species_rows:
            key = keys[int(row.get("file_name", 0))]
            sci = (row.get("species") or "").strip()
            out[key].taxa.append(Taxon(
                scientific=sci, common=(row.get("common_name") or "").strip(),
                category=category_from_taxonomy(row.get("kingdom", ""), row.get("class", ""), sci),
                score=float(row.get("score", 0.0))))
        for j in jobs:
            k = j.key
            out[k].taxa.sort(key=lambda t: t.score, reverse=True)
            if j.checklist is not None and not self.settings.get("location_strict", False):
                out[k].note = soft_list(out[k].taxa, j.checklist) or out[k].note
            out[k].taxa = out[k].taxa[:5]
            if j.checklist is not None:   # use the checklist's (regional / eBird) common names
                for t in out[k].taxa:
                    entry = j.checklist.species.get(" ".join(t.scientific.split()[:2]).lower())
                    if entry and entry[1]:
                        t.common = entry[1]


OFF_LIST_WEIGHT = 0.2      # a species on none of the lists needs ~5x the evidence (the AI is the fallback)


def soft_list(taxa, checklist) -> str:
    """The place's species list as a hint, never a wall: species recorded there in the trip's season are
    preferred, those recorded there at other times or only elsewhere in the country less so, the others least.
    Re-weights `taxa` in place (best first) and returns a note when the winner is not expected there."""
    if not taxa or checklist is None:
        return ""
    cats = set(getattr(checklist, "categories", ()) or ())
    weigh = getattr(checklist, "weight", None)
    total = sum(t.score for t in taxa)
    w_of = []
    for t in taxa:
        if t.category not in cats:
            w = 1.0
        elif weigh is not None:
            w = weigh(t.scientific)
        else:
            w = 1.0 if " ".join(t.scientific.split()[:2]).lower() in checklist.species else 0.0
        w_of.append(w)
        t.score *= max(w, OFF_LIST_WEIGHT) if w < 1.0 else 1.0
    rest = max(0.0, 1.0 - total) * 0.6                  # the classes below the top few
    z = sum(t.score for t in taxa) + rest
    if z > 0:
        for t in taxa:
            t.score = min(1.0, t.score / z)
    order = sorted(range(len(taxa)), key=lambda i: taxa[i].score, reverse=True)
    taxa[:] = [taxa[i] for i in order]
    w0 = w_of[order[0]]
    if w0 >= 1.0 or taxa[0].category not in cats:
        return ""
    label = getattr(checklist, "label", "") or "your area"
    info = getattr(checklist, "info", None) or {}
    from ..location import AREA, COUNTRY
    if w0 >= AREA and info.get("month"):
        return f"recorded around {label} but not usually in {info.get('season', 'this season')} - please check"
    if w0 >= COUNTRY and info.get("in_season") is not None:
        return f"not recorded around {label} (only elsewhere in {info.get('country_name') or 'the country'}) - please check"
    return f"not on the {label} list - please check"
    cats = set(getattr(checklist, "categories", ()) or ())
    total = sum(t.score for t in taxa)
    on = []
    for t in taxa:
        listed = (t.category not in cats) or (" ".join(t.scientific.split()[:2]).lower() in checklist.species)
        on.append(listed)
        if not listed:
            t.score *= OFF_LIST_WEIGHT
    rest = max(0.0, 1.0 - total) * 0.6                  # the classes below the top few
    z = sum(t.score for t in taxa) + rest
    if z > 0:
        for t in taxa:
            t.score = min(1.0, t.score / z)
    order = sorted(range(len(taxa)), key=lambda i: taxa[i].score, reverse=True)
    taxa[:] = [taxa[i] for i in order]
    if not on[order[0]] and taxa[0].category in cats:
        label = getattr(checklist, "label", "") or "your countries"
        return f"not on the {label} list - please check"
    return ""

