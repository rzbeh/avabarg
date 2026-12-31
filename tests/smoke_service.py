"""End-to-end check against a running instance. Uses only the public demo clip."""
import io
import json
import os
from pathlib import Path
import secrets
import time
from urllib.error import HTTPError
from urllib.request import Request, urlopen
import wave

from avabarg.studio.audio import pack

BASE = os.environ.get("STUDIO_URL", "http://127.0.0.1:8784")
HEADERS = {"Authorization": "Bearer "+secrets.token_hex(32),
           "X-Voice-Consent": "granted", "Content-Type": "audio/wav"}


def request(path, method="GET", data=None):
    with urlopen(Request(BASE+path, data=data, method=method, headers=HEADERS), timeout=15) as r:
        return r.read()


def main():
    for _ in range(120):
        try:
            if json.loads(request("/health/ready"))["ok"]:
                break
        except OSError:
            pass
        time.sleep(5)
    else:
        raise RuntimeError("Worker did not become ready")
    try:
        payload = pack(Path("docs/prompt.pcm").read_bytes())
        for expected in ("accepted", "duplicate"):
            result = request("/v1/jobs/echo", "POST", payload)
            assert json.loads(result)["submission"] == expected
        for _ in range(150):
            report = json.loads(request("/v1/job"))
            if report["state"] in ("done", "failed"):
                break
            time.sleep(2)
        assert report["state"] == "done", report["state"]
        assert report["transcript"] and report["readback"]
        assert report["comparison"]["words"] >= 3
        with wave.open(io.BytesIO(request("/v1/job/audio")), "rb") as w:
            assert w.getparams()[:3] == (1, 2, 24000)
            assert 12000 < w.getnframes() < 15*24000
        print({k: report[k] for k in ("draws", "source_s", "output_s", "processing_s", "comparison")})
    finally:
        request("/v1/job", "DELETE")
    try:
        request("/v1/job")
    except HTTPError as e:
        assert e.code == 404
    else:
        raise AssertionError("Data still readable after DELETE")


if __name__ == "__main__":
    main()
