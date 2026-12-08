# Vaanam (c) 2026 Varun Marimuthu - free software under the GNU GPL v3 or later, no warranty (see LICENSE). SPDX-License-Identifier: GPL-3.0-or-later
"""Cloud AI under rate limits and quotas (0.13.1): waits instead of failing, stops on an empty quota, says why."""
import json

import pytest
from PIL import Image

from wildsort.engines import cloud
from wildsort.engines.base import Job
from wildsort.engines.cloud import CloudEngine, CloudError


class Resp:
    def __init__(self, code, body, headers=None):
        self.status_code, self.text, self.headers = code, body if isinstance(body, str) else json.dumps(body), headers or {}

    def json(self):
        return json.loads(self.text)


OK = {"candidates": [{"content": {"parts": [{"text": json.dumps(
    {"category": "bird", "common_name": "Sri Lanka Frogmouth", "scientific_name": "Batrachostomus moniliger",
     "confidence": 0.93, "alternatives": [], "note": ""})}]}}]}


def engine(monkeypatch, replies, log=None):
    e = CloudEngine("gemini", {"gemini_api_key": "k", "gemini_model": "gemini-flash-latest", "cloud_workers": 2},
                    log=(log.append if log is not None else lambda m: None))
    seq = list(replies)
    monkeypatch.setattr(e.session, "post", lambda *a, **k: seq.pop(0) if len(seq) > 1 else seq[0])
    clock = [0.0]   # simulated time: waits finish instantly
    monkeypatch.setattr(cloud.time, "monotonic", lambda: clock[0])
    monkeypatch.setattr(cloud.time, "sleep", lambda s: clock.__setitem__(0, clock[0] + s))
    e.clock = clock
    return e


def job(k="a"):
    return Job(k, Image.new("RGB", (64, 64)), None, None, "", 1.0, None)


def test_rate_limit_waits_then_succeeds(monkeypatch):
    limited = Resp(429, {"error": {"status": "RESOURCE_EXHAUSTED", "details": [{"retryDelay": "2s"}]}})
    e = engine(monkeypatch, [limited, limited, Resp(200, OK)])
    clock = e.clock
    p = e.predict([job()])["a"]
    assert p.taxa[0].common == "Sri Lanka Frogmouth" and not e.failures
    assert clock[0] >= 3        # honoured Gemini's retryDelay instead of hammering the limit


def test_daily_quota_stops_the_cloud(monkeypatch):
    quota = Resp(429, {"error": {"message": "Quota exceeded for metric generate_content_free_tier_requests, "
                                             "limit: 0, quotaId: GenerateRequestsPerDayPerProjectPerModel-FreeTier"}})
    e = engine(monkeypatch, [quota])
    with pytest.raises(CloudError) as info:
        e.predict([job()])
    assert info.value.fatal and "quota" in str(info.value).lower()


def test_failures_are_explained_in_the_log(monkeypatch):
    log = []
    e = engine(monkeypatch, [Resp(503, "busy")], log)
    out = e.predict([job("a"), job("b")])
    assert all(not p.taxa for p in out.values())
    e.close()
    assert any("no answer for 2 photo(s)" in m and "service busy (503)" in m for m in log)


def test_cloud_that_never_answers_is_stopped(monkeypatch):
    e = engine(monkeypatch, [Resp(503, "busy")])
    jobs = [job(str(i)) for i in range(40)]
    with pytest.raises(CloudError) as info:
        e.predict(jobs)
    assert info.value.fatal and "did not answer" in str(info.value)
    assert sum(e.failures.values()) <= e.STOP_AFTER + 2        # the other photos were not tried at all
