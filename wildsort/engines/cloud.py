# Vaanam (c) 2026 Varun Marimuthu - free software under the GNU GPL v3 or later, no warranty (see LICENSE). SPDX-License-Identifier: GPL-3.0-or-later
"""Cloud engines: send a small JPEG preview (not the RAW) to Gemini or Claude.

Only a ~1024 px preview leaves the computer. Plain HTTPS calls are used rather than
vendor SDKs so model updates only need a settings change.
"""
from __future__ import annotations

import base64
import io
import json
import re
import threading
import time
from collections import Counter
from concurrent.futures import ThreadPoolExecutor

from ..categories import ALL_CATEGORIES, Prediction, Taxon
from .base import Engine, Job

PROMPT = """You are an expert field naturalist sorting a wildlife photographer's photos.
Identify the main subject of this photo.{{region}}

Reply with JSON only, no other text:
{{"category": one of {cats},
 "common_name": "English common name of the species, or empty",
 "scientific_name": "Genus species, or empty if not identifiable to species",
 "confidence": number from 0 to 1 for the species (or for the category if no species),
 "alternatives": [up to 2 other likely species, each {{"common_name": "...", "scientific_name": "...",
                  "confidence": 0-1}}; empty list if none],
 "note": "max 10 words, e.g. what makes the ID uncertain"}}

Rules: "person" if people are the main subject. "landscape" for scenery with no clear
animal. "tree" for trees/forest. "plant" for flowers and other plants. "insect" for insects,
"invertebrate" for spiders and other invertebrates. "non_wildlife" for anything else
(vehicles, buildings, blurry or empty frames). Be honest about uncertainty: if the bird
or animal is too small, blurred or hidden to tell the species, give a low confidence."""

_CATS = sorted(ALL_CATEGORIES)


class CloudError(Exception):
    def __init__(self, msg, fatal=False):
        super().__init__(msg)
        self.fatal = fatal  # bad key / bad model name: stop the run instead of failing every photo


class CloudEngine(Engine):
    def __init__(self, provider: str, settings: dict, log=print):
        super().__init__(settings, log)
        import requests
        self.requests = requests
        self.provider = provider
        self.name = provider
        self.key = settings.get(f"{provider}_api_key", "").strip()
        self.model = settings.get(f"{provider}_model", "").strip()
        if not self.key:
            raise RuntimeError(f"No {provider.title()} API key set. Add it with the 'API keys' button in the top bar.")
        self.prompt = PROMPT.format(cats=json.dumps(_CATS))
        self.session = requests.Session()
        self._init_counters()

    def _init_counters(self):
        self.failures: Counter = Counter()      # why photos got no cloud answer (shown in the log)
        self.first_failure = ""
        self.answered = 0
        self.failed_in_a_row = 0                # many failures and no answer at all: stop asking this run
        self._lock = threading.Lock()
        self._pause_until = 0.0                 # rate limit hit: every worker waits until then
        self._stop: CloudError | None = None    # set once the cloud is given up: other workers stop at once

    STOP_AFTER = 8                              # consecutive failures (with no answer yet) before giving up

    def _wait_for_slot(self):
        while True:
            with self._lock:
                wait = self._pause_until - time.monotonic()
            if wait <= 0:
                return
            time.sleep(min(wait, 1.0))

    @staticmethod
    def _retry_after(r, default: float) -> float:
        """Seconds to wait, from the Retry-After header or Gemini's "retryDelay": "37s"."""
        try:
            if r.headers.get("retry-after"):
                return max(1.0, float(r.headers["retry-after"]))
        except (TypeError, ValueError):
            pass
        m = re.search(r'"retryDelay"\s*:\s*"(\d+(?:\.\d+)?)s"', r.text or "")
        return max(default, float(m.group(1)) + 1) if m else default

    @staticmethod
    def _quota_used_up(text: str) -> bool:
        t = (text or "").lower()
        return ("perday" in t or "per day" in t or "daily" in t or "limit: 0" in t
                or "insufficient_quota" in t or "credit balance is too low" in t)

    # ------------------------------------------------------------------ API calls
    def _post(self, url, headers, body):
        delay = 4.0
        for attempt in range(6):
            if getattr(self, "_stop", None) is not None:
                raise self._stop
            self._wait_for_slot()
            try:
                r = self.session.post(url, headers=headers, json=body, timeout=90)
            except self.requests.RequestException as e:
                if attempt == 5:
                    raise CloudError(f"network error: {e}")
                time.sleep(delay); delay *= 2
                continue
            if r.status_code == 429 and self._quota_used_up(r.text):
                raise CloudError(f"{self.provider.title()} quota used up for today (free tier or billing limit). "
                                 f"Details: {r.text[:200]}", fatal=True)
            if r.status_code in (429, 500, 502, 503, 504, 529):
                if attempt == 5:
                    raise CloudError("rate limit - too many requests per minute" if r.status_code == 429
                                     else f"service busy ({r.status_code})")
                wait = self._retry_after(r, delay) if r.status_code == 429 else delay
                with self._lock:   # everyone pauses, instead of four workers hammering the limit
                    self._pause_until = max(self._pause_until, time.monotonic() + wait)
                delay = min(delay * 2, 60)
                continue
            if r.status_code >= 400:
                raise CloudError(f"{self.provider} error {r.status_code}: {r.text[:300]}",
                                 fatal=r.status_code in (400, 401, 403, 404))
            return r.json()
        raise CloudError("no response")

    def _ask(self, jpeg_b64: str, region: str = "", hints=None) -> str:
        extra = f" The photo was taken in or near: {region}. Prefer species that occur there." if region else ""
        if hints:
            extra += (" A smaller local model was unsure; its best guesses were: " + "; ".join(hints)
                      + ". These may be wrong - judge from the photo yourself.")
        prompt = self.prompt.replace("{region}", extra)
        if self.provider == "gemini":
            url = f"https://generativelanguage.googleapis.com/v1beta/models/{self.model}:generateContent"
            body = {
                "contents": [{"parts": [
                    {"inline_data": {"mime_type": "image/jpeg", "data": jpeg_b64}},
                    {"text": prompt}]}],
                "generationConfig": {"responseMimeType": "application/json", "temperature": 0},
            }
            data = self._post(url, {"x-goog-api-key": self.key}, body)
            try:
                return data["candidates"][0]["content"]["parts"][0]["text"]
            except (KeyError, IndexError):
                raise CloudError(f"unexpected Gemini reply: {str(data)[:200]}")
        url = "https://api.anthropic.com/v1/messages"
        headers = {"x-api-key": self.key, "anthropic-version": "2023-06-01"}
        body = {
            "model": self.model, "max_tokens": 500,
            "messages": [{"role": "user", "content": [
                {"type": "image", "source": {"type": "base64", "media_type": "image/jpeg", "data": jpeg_b64}},
                {"type": "text", "text": prompt}]}],
        }
        data = self._post(url, headers, body)
        return "".join(b.get("text", "") for b in data.get("content", []) if b.get("type") == "text")

    # ------------------------------------------------------------------ parsing
    @staticmethod
    def parse(text: str, engine: str) -> Prediction:
        m = re.search(r"\{.*\}", text or "", re.S)
        if not m:
            return Prediction(engine=engine, note="cloud reply had no JSON")
        try:
            d = json.loads(m.group(0))
        except ValueError:
            return Prediction(engine=engine, note="cloud reply was not valid JSON")
        cat = str(d.get("category", "")).strip().lower()
        if cat not in ALL_CATEGORIES:
            cat = "non_wildlife" if cat else ""
        try:
            conf = max(0.0, min(1.0, float(d.get("confidence", 0))))
        except (TypeError, ValueError):
            conf = 0.0
        p = Prediction(engine=engine, note=str(d.get("note", ""))[:120])
        if cat:
            p.scene[cat] = conf
        sci = str(d.get("scientific_name", "") or "").strip()
        common = str(d.get("common_name", "") or "").strip()
        if sci or common:
            p.taxa.append(Taxon(scientific=sci, common=common, category=cat, score=conf))
        alts = d.get("alternatives") if isinstance(d.get("alternatives"), list) else []
        for a in alts[:2]:
            if not isinstance(a, dict):
                continue
            a_sci = str(a.get("scientific_name", "") or "").strip()
            a_common = str(a.get("common_name", "") or "").strip()
            try:
                a_conf = max(0.0, min(1.0, float(a.get("confidence", 0))))
            except (TypeError, ValueError):
                a_conf = 0.0
            if a_sci or a_common:
                p.taxa.append(Taxon(scientific=a_sci, common=a_common, category=cat, score=min(a_conf, conf)))
        return p

    def _one(self, job: Job):
        if getattr(self, "_stop", None) is not None:
            raise self._stop
        try:
            # send the MegaDetector crop of the animal whenever there is one (more detail, fewer tokens)
            img = job.crop if job.crop is not None else job.image
            img = img.copy()
            img.thumbnail((1024, 1024))
            buf = io.BytesIO()
            img.save(buf, "JPEG", quality=88)
            text = self._ask(base64.b64encode(buf.getvalue()).decode("ascii"), job.region, job.hints)
            with self._lock:
                self.answered += 1
                self.failed_in_a_row = 0
            return job.key, self.parse(text, self.name)
        except CloudError as e:
            if e.fatal:
                self._stop = e
                raise
            self._failed(str(e))
            return job.key, Prediction(engine=self.name, note=str(e))
        except Exception as e:   # odd reply / image problem: this photo goes to review, the run continues
            self._failed(f"cloud reply unusable ({e.__class__.__name__}: {e})")
            return job.key, Prediction(engine=self.name, note=f"cloud reply unusable ({e.__class__.__name__})")

    def _failed(self, msg: str):
        if not hasattr(self, "_lock"):
            self._init_counters()
        with self._lock:
            self.failures[msg.split(":")[0][:60]] += 1
            if not self.first_failure:
                self.first_failure = msg[:300]
            self.failed_in_a_row += 1
            give_up = self.answered == 0 and self.failed_in_a_row >= self.STOP_AFTER
        if give_up:   # e.g. wrong model name, key without access, provider down: do not wait 30 minutes
            self._stop = CloudError(f"{self.provider.title()} did not answer the first {self.STOP_AFTER} photos "
                             f"({self.first_failure}) - cloud AI stopped for this run", fatal=True)
            raise self._stop

    def close(self):
        if getattr(self, "failures", None):
            n = sum(self.failures.values())
            why = ", ".join(f"{k} ({v})" for k, v in self.failures.most_common(3))
            self.log(f"{self.provider.title()}: no answer for {n} photo(s) - {why}. First error: {self.first_failure}")
        super().close()

    def predict(self, jobs):
        workers = max(1, int(self.settings.get("cloud_workers", 4)))
        with ThreadPoolExecutor(max_workers=workers) as ex:
            return dict(ex.map(self._one, jobs))
