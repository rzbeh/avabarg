"""One warm model pair on a small host. Session-specific job handles never leave Python."""
from base64 import b64decode, b64encode
from collections import deque
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from hashlib import sha256
import logging
from threading import BoundedSemaphore, Event, Lock, Timer
from time import monotonic

from avabarg.studio.audio import MAX_BYTES, UnusableRecording, validate

STAGES = {"transcribing": (4, 12), "phonetics": (12, 30),
          "synthesizing": (30, 94), "checking": (95, 99)}


class Cancelled(Exception):
    pass


@dataclass
class Job:
    key: str
    fingerprint: bytes
    status: dict = field(default_factory=lambda: dict(state="queued", progress=0, ahead=0))
    stopped: Event = field(default_factory=Event)
    audio: bytes = b""
    timer: Timer | None = None
    lock: Lock = field(default_factory=Lock)

    def expire_after(self, seconds):
        if self.timer:
            self.timer.cancel()
        self.timer = Timer(seconds, self.discard)
        self.timer.daemon = True
        self.timer.start()

    def discard(self):
        with self.lock:
            if self.timer:
                self.timer.cancel()
            self.stopped.set()
            self.status = {}
            self.audio = b""

    def progress(self, stage, index, total):
        with self.lock:
            if self.stopped.is_set():
                raise Cancelled
            low, high = STAGES[stage]
            pct = max(self.status["progress"], low+int((high-low)*index/total))
            self.status = dict(state=stage, progress=pct)

    def finish(self, status, audio=b""):
        with self.lock:
            if not self.stopped.is_set():
                self.status = status
                self.audio = audio
                self.expire_after(600)


class Studio:
    def __init__(self, factory=None):
        self.executor = ThreadPoolExecutor(max_workers=1, thread_name_prefix="avabarg")
        self.slots = BoundedSemaphore(3)
        self.factory = factory
        self.pipeline = None

    def process(self, job, data, mode):
        try:
            if job.stopped.is_set():
                return
            if self.pipeline is None:
                with job.lock:
                    if job.stopped.is_set():
                        return
                    job.status = dict(state="warming", progress=1)
                if self.factory is None:
                    from avabarg.studio.pipeline import Pipeline
                    self.factory = Pipeline
                self.pipeline = self.factory(threads=2)
            job.progress("transcribing", 0, 1)
            audio, report = self.pipeline.run(data, mode, job.progress)
            job.finish(dict(state="done", progress=100, **report), audio[44:])
        except Cancelled:
            pass
        except UnusableRecording:
            job.finish(dict(state="failed", error="speech"))
        except Exception as exc:
            logging.warning("Inference worker error (%s)", type(exc).__name__)
            job.finish(dict(state="failed", error="inference" if self.pipeline else "startup"))
        finally:
            self.slots.release()


class Session:
    """Per-tab job and response. Never share recordings through Streamlit's data cache."""
    def __init__(self):
        self.last = None
        self.job = None
        self.starts = deque()

    def reply(self, studio, message):
        if not isinstance(message, dict):
            return None
        seq = message.get("seq")
        if not isinstance(seq, str) or not 1 <= len(seq) <= 80:
            return None
        if self.last == seq:
            return None
        self.last = seq
        try:
            status, body = self.dispatch(studio, message)
        except (ValueError, TypeError):
            status, body = 422, {"detail": "duration"}
        return dict(seq=seq, status=status, body=body)

    def dispatch(self, studio, message):
        key, action = message.get("key"), message.get("action")
        if not isinstance(key, str) or len(key) != 64:
            return 401, {}
        job = self.job
        if action in ("echo", "passage"):
            raw = message.get("audio")
            if message.get("consent") is not True:
                return 403, {}
            if not isinstance(raw, str) or len(raw) > 4*((MAX_BYTES+2)//3):
                return 413, {"detail": "duration"}
            data = b64decode(raw, validate=True)
            validate(data)
            fingerprint = sha256(action.encode()+data).digest()
            if job and not job.stopped.is_set():
                if job.key == key and job.fingerprint == fingerprint:
                    return 202, {"submission": "duplicate"}
                return 409, {}
            now = monotonic()
            while self.starts and self.starts[0] <= now-60:
                self.starts.popleft()
            if len(self.starts) >= 6:
                return 429, {"detail": "throttled"}
            if not studio.slots.acquire(blocking=False):
                return 429, {"detail": "full"}
            self.starts.append(now)
            self.job = Job(key, fingerprint)
            self.job.expire_after(1500)
            studio.executor.submit(studio.process, self.job, data, action)
            return 202, {"submission": "accepted"}
        if not job or key != job.key or job.stopped.is_set():
            return 404, {"detail": "expired"}
        if action == "delete":
            job.discard()
            self.job = None
            return 204, None
        with job.lock:
            if action == "status":
                return 200, job.status.copy()
            if action == "audio" and job.audio:
                return 200, b64encode(job.audio).decode("ascii")
        return 404, {"detail": "expired"}
