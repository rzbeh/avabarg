"""Exercise only broker admission and claiming against an isolated test namespace."""
from concurrent.futures import ThreadPoolExecutor
from collections import Counter
import os
from pathlib import Path
from secrets import token_hex
from threading import Barrier

from redis import Redis

from avabarg.studio.audio import pack
from avabarg.studio.broker import Broker


def main():
    root = "avabarg:probe:" + token_hex(16) + ":"
    client = Redis.from_url(os.environ["TEST_REDIS_URL"], socket_timeout=10)
    broker = Broker(client, namespace=root, capacity=8)
    wav = pack(Path("docs/prompt.pcm").read_bytes())
    burst = 32
    gate = Barrier(burst, timeout=30)

    def submit(i):
        gate.wait()
        return broker.submit(str(i), "echo", wav, f"peer-{i}")

    def consume(_):
        claimed = []
        while job := broker.claim():
            assert job.audio == wav
            claimed.append(job.job)
            assert broker.finish(job, "done", {})
        return claimed

    try:
        with ThreadPoolExecutor(burst) as pool:
            counts = Counter(pool.map(submit, range(burst)))
        assert counts == {"accepted": 8, "full": 24}, counts
        with ThreadPoolExecutor(4) as pool:
            jobs = [item for batch in pool.map(consume, range(4)) for item in batch]
        metrics = broker.metrics()
        assert len(set(jobs)) == len(jobs) == 8
        assert metrics["queued"] == metrics["running"] == 0
        print(f"{burst} concurrent submissions, {len(wav)} bytes per clip, 4 simulated consumers")
        print(metrics)
    finally:
        keys = list(client.scan_iter(root+"*"))
        if keys:
            client.delete(*keys)
        client.close()


if __name__ == "__main__":
    main()
