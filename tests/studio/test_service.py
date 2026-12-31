"""Contract and failure tests against an isolated namespace on a real Redis primary."""
from concurrent.futures import ThreadPoolExecutor
from hashlib import sha256
import os
import secrets
import unittest

from fastapi.testclient import TestClient
from redis import Redis

from avabarg.studio.api import create_app
from avabarg.studio.audio import MAX_BYTES, pack
from avabarg.studio.broker import Broker
from avabarg.studio.worker import execute


class Service(unittest.TestCase):
    def setUp(self):
        self.root = "avabarg:test:" + secrets.token_hex(12) + ":"
        self.redis = Redis.from_url(os.environ["TEST_REDIS_URL"], socket_timeout=4)
        self.db = Broker(self.redis, self.root, capacity=2, per_minute=3)
        self.token = secrets.token_hex(32)
        self.headers = {"Authorization": "Bearer " + self.token, "X-Voice-Consent": "granted",
                        "Content-Type": "audio/wav"}
        self.wav = pack(b"\x00\x10" * 48000)
        self.http = TestClient(create_app(self.db))
        self.addCleanup(self.clean)

    def clean(self):
        self.http.close()
        keys = list(self.redis.scan_iter(self.root + "*"))
        if keys:
            self.redis.delete(*keys)
        self.redis.close()

    def post(self, data=None, **headers):
        return self.http.post("/v1/jobs/echo", content=self.wav if data is None else data,
                              headers={**self.headers, **headers})

    def test_rejects_before_enqueue(self):
        self.assertEqual(self.post(Authorization="").status_code, 401)
        self.assertEqual(self.post(**{"X-Voice-Consent": ""}).status_code, 403)
        self.assertEqual(self.post(**{"Content-Type": "audio/mp3"}).status_code, 415)
        for data in (b"", b"X"*len(self.wav), self.wav[:-2], self.wav[:22]+b"xx"+self.wav[24:]):
            self.assertEqual(self.post(data).status_code, 422)
        self.assertEqual(self.post(bytes(MAX_BYTES+1)).status_code, 413)
        self.assertEqual(self.db.metrics()["queued"], 0)

    def test_round_trip_and_ownership(self):
        self.assertEqual(self.http.get("/health/ready").status_code, 503)
        self.db.heartbeat("worker")
        self.assertEqual(self.http.get("/health/ready").status_code, 200)
        self.assertEqual(self.post().json(), {"submission": "accepted"})
        self.assertEqual(self.post().json(), {"submission": "duplicate"})
        self.assertEqual(self.post(self.wav[:-2]+b"xx").status_code, 409)
        other = {"Authorization": "Bearer " + secrets.token_hex(32)}
        self.assertEqual(self.http.get("/v1/job", headers=other).status_code, 404)
        self.http.delete("/v1/job", headers=other)
        claim = self.db.claim()
        self.assertEqual(claim.job, sha256(bytes.fromhex(self.token)).hexdigest())
        self.assertIsNone(self.db.claim())
        key = self.root+"job:"+claim.job
        self.assertTrue(0 < self.redis.ttl(key) <= 1500)
        self.assertTrue(self.db.touch(claim, "synthesizing", 47))
        self.assertEqual(self.http.get("/v1/job", headers=self.headers).json()["progress"], 47)
        self.assertTrue(self.db.finish(claim, "done", {"transcript": "سلام"}, self.wav))
        self.assertFalse(self.redis.hexists(key, "input"))
        self.assertTrue(0 < self.redis.ttl(key) <= 600)
        self.assertFalse(self.db.finish(claim, "failed", {}))
        self.assertEqual(self.post().json()["submission"], "duplicate")
        result = self.http.get("/v1/job/audio", headers=self.headers)
        self.assertEqual(result.content, self.wav)
        self.assertIn("no-store", result.headers["Cache-Control"])
        pcm = self.http.get("/v1/job/audio", headers={**self.headers, "Accept": "application/octet-stream"})
        self.assertEqual(pcm.content, self.wav[44:])
        metrics = self.http.get("/metrics").text
        for secret in (self.token, claim.job, "سلام"):
            self.assertNotIn(secret, metrics)
        self.assertEqual(self.http.delete("/v1/job", headers=self.headers).status_code, 204)
        self.assertIsNone(self.db.status(claim.job))
        self.assertIsNone(self.db.audio(claim.job))

    def test_racing_duplicates_and_backpressure(self):
        with ThreadPoolExecutor(8) as pool:
            results = list(pool.map(lambda _: self.db.submit("a", "echo", self.wav, "local"), range(16)))
        self.assertEqual(results.count("accepted"), 1)
        self.assertEqual(results.count("duplicate"), 15)
        self.assertEqual(self.db.submit("b", "echo", self.wav, "local"), "accepted")
        self.assertEqual(self.db.status("b")["ahead"], 1)
        self.assertEqual(self.db.claim().job, "a")
        full = self.post()
        self.assertEqual(full.status_code, 429)
        self.assertIn("Retry-After", full.headers)
        self.assertEqual(self.db.claim().job, "b")
        self.assertIsNone(self.db.claim())

    def test_expired_workers_cannot_publish(self):
        self.db.submit("a", "echo", self.wav, "local")
        first = self.db.claim()
        self.redis.zadd(self.root+"running", {"a": 0})
        self.assertFalse(self.db.touch(first))
        second = self.db.claim()
        self.assertNotEqual(first.owner, second.owner)
        self.assertFalse(self.db.finish(first, "done", {}, self.wav))
        self.redis.zadd(self.root+"running", {"a": 0})
        self.assertIsNone(self.db.claim())
        self.assertEqual(self.db.status("a")["error"], "worker_lost")
        self.assertFalse(self.redis.hexists(self.root+"job:a", "input"))
        self.assertEqual(self.db.metrics()["recovered_total"], 1)

    def test_cancellation_during_inference_and_resubmit(self):
        self.db.submit("a", "echo", self.wav, "local")
        old = self.db.claim()
        db = self.db

        class Model:
            def run(self, payload, mode, progress):
                db.drop("a")
                db.submit("a", mode, payload, "local")
                progress("synthesizing", 1, 2)
                raise AssertionError("a deleted job should stop at the next checkpoint")

        self.assertFalse(execute(db, "w", old, Model()))
        new = db.claim()
        self.assertFalse(db.finish(old, "done", {}, self.wav))
        self.assertTrue(db.finish(new, "done", {}, self.wav))
        self.assertEqual(db.metrics()["done_total"], 1)

    def test_throttle_and_expiry(self):
        for i in range(3):
            self.assertEqual(self.db.submit(str(i), "echo", self.wav, "x"), "accepted")
            self.redis.zadd(self.root+"expiry", {str(i): 0})
        self.assertEqual(self.db.submit("next", "echo", self.wav, "x"), "throttled")
        self.assertEqual(self.db.metrics()["expired_total"], 3)
        self.assertEqual(self.db.submit("next", "echo", self.wav, "y"), "accepted")
        self.assertEqual(self.db.claim().job, "next")
