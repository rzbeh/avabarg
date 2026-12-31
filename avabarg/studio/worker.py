"""One model pair per process. A heartbeat remains live during blocking inference."""
from contextlib import contextmanager
import logging
import os
import secrets
import threading
import time

from redis.exceptions import RedisError

from .audio import UnusableRecording
from .broker import Broker

log = logging.getLogger("avabarg.worker")


class LeaseLost(Exception):
    pass


@contextmanager
def renew(broker, worker, claim):
    done = threading.Event()
    lost = threading.Event()

    def pulse():
        while not done.wait(min(8, broker.lease/3)):
            try:
                broker.heartbeat(worker)
                if broker.touch(claim):
                    continue
            except RedisError:
                pass
            lost.set()
            return

    thread = threading.Thread(target=pulse, daemon=True)
    thread.start()
    try:
        yield lost
    finally:
        done.set()
        thread.join(timeout=2)


def execute(broker, worker, claim, pipeline):
    peak = 0
    with renew(broker, worker, claim) as lost:
        def progress(stage, index, total):
            nonlocal peak
            low, high = {"transcribing": (4, 12), "phonetics": (12, 30),
                         "synthesizing": (30, 94), "checking": (95, 99)}[stage]
            peak = max(peak, low + int((high-low)*index/total))
            if lost.is_set() or not broker.touch(claim, stage, peak):
                raise LeaseLost()

        try:
            audio, report = pipeline.run(claim.audio, claim.mode, progress)
        except LeaseLost:
            return False
        except RedisError:
            raise
        except UnusableRecording:
            return broker.finish(claim, "failed", {"error": "speech"})
        except Exception as exc:
            # Exception messages can contain phonemes, transcripts or paths.
            log.warning("inference failed (%s)", type(exc).__name__)
            return broker.finish(claim, "failed", {"error": "inference"})
        return broker.finish(claim, "done", report, audio)


def serve(pipeline, broker):
    worker = secrets.token_hex(12)
    next_heartbeat = 0
    log.info("worker ready")
    while True:
        try:
            if time.monotonic() >= next_heartbeat:
                broker.heartbeat(worker)
                next_heartbeat = time.monotonic()+8
            claim = broker.claim()
            if claim is None:
                time.sleep(0.4)
                continue
            execute(broker, worker, claim, pipeline)
            del claim
        except RedisError:
            log.warning("broker temporarily unavailable")
            time.sleep(2)


if __name__ == "__main__":
    from .pipeline import Pipeline
    logging.basicConfig(level=logging.INFO)
    serve(Pipeline(int(os.getenv("CPU_THREADS", "2"))), Broker.connect())
