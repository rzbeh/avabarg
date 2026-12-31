from dataclasses import dataclass
from hashlib import sha256
import json
import os
from pathlib import Path
import secrets

from redis import Redis


@dataclass(frozen=True)
class Claim:
    job: str
    owner: str
    mode: str
    audio: bytes


class Broker:
    def __init__(self, client, namespace="avabarg:v2:", capacity=8, lease=45, per_minute=6):
        self.redis = client
        self.root = namespace
        self.capacity = capacity
        self.lease = lease
        self.rate = per_minute
        self.script = client.register_script(Path(__file__).with_name("queue.lua").read_text(encoding="utf-8"))

    @classmethod
    def connect(cls):
        return cls(Redis.from_url(os.getenv("REDIS_URL", "redis://127.0.0.1:6379/0"),
                                  socket_connect_timeout=2, socket_timeout=5),
                   capacity=int(os.getenv("QUEUE_CAPACITY", "8")),
                   per_minute=int(os.getenv("SUBMITS_PER_MINUTE", "6")))

    def _op(self, action, ident, *args):
        return self.script(keys=[self.root], args=[action, ident, self.capacity, self.lease, *args])

    def submit(self, job, mode, data, peer):
        digest = sha256(mode.encode()+data).hexdigest()
        return self._op("submit", job, digest, mode, data, sha256(peer.encode()).hexdigest(), self.rate).decode()

    def claim(self):
        owner = secrets.token_hex(16)
        row = self._op("claim", "", owner)
        if row:
            return Claim(row[0].decode(), owner, row[1].decode(), row[2])

    def touch(self, claim, *stage):
        return bool(self._op("touch", claim.job, claim.owner, *stage))

    def finish(self, claim, state, report, output=b""):
        return bool(self._op("finish", claim.job, claim.owner, state,
                            json.dumps(report, allow_nan=False), output))

    def drop(self, job):
        self._op("drop", job)

    def status(self, job):
        state, progress, report = self.redis.hmget(self.root+"job:"+job, "state", "progress", "report")
        if not state:
            return None
        data = {"state": state.decode(), "progress": int(progress)}
        if report:
            data.update(json.loads(report))
        if state == b"queued":
            rank = self.redis.zrank(self.root+"waiting", job)
            data["ahead"] = rank or 0
        return data

    def audio(self, job):
        return self.redis.hget(self.root+"job:"+job, "output")

    def heartbeat(self, worker):
        pipe = self.redis.pipeline()
        pipe.zadd(self.root+"workers", {worker: self.redis.time()[0]+30})
        pipe.zremrangebyscore(self.root+"workers", "-inf", self.redis.time()[0])
        pipe.execute()

    def metrics(self):
        now = self.redis.time()[0]
        pipe = self.redis.pipeline(transaction=False)
        for k in ("waiting", "running"):
            pipe.zcard(self.root+k)
        pipe.zcount(self.root+"workers", "("+str(now), "+inf")
        pipe.hgetall(self.root+"totals")
        queued, running, workers, counts = pipe.execute()
        return dict(queued=queued, running=running, workers=workers,
                    **{k.decode()+"_total": int(v) for k, v in counts.items()})
