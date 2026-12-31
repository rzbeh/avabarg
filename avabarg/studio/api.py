"""Stateless HTTP boundary. Does not import any ML packages."""
from hashlib import sha256
from pathlib import Path
import re

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import JSONResponse, Response, FileResponse
from fastapi.staticfiles import StaticFiles
from redis.exceptions import RedisError
from starlette.concurrency import run_in_threadpool

from .audio import validate, UnusableRecording, MAX_BYTES
from .broker import Broker

ROOT = Path(__file__).resolve().parents[2]
ASSETS = ROOT / "studio"


def identity(request):
    match = re.fullmatch(r"Bearer ([0-9a-f]{64})", request.headers.get("authorization", ""))
    if not match:
        raise HTTPException(401, "token")
    return sha256(bytes.fromhex(match.group(1))).hexdigest()


def create_app(broker=None):
    db = broker or Broker.connect()
    app = FastAPI(title="Avabarg Voice Studio", version="2.0.0",
                  docs_url=None, redoc_url=None)

    @app.exception_handler(RedisError)
    async def unavailable(request, exc):
        return JSONResponse({"detail": "busy"}, status_code=503, headers={"Retry-After":"5"})

    @app.middleware("http")
    async def policy(request, call_next):
        response = await call_next(request)
        response.headers["Referrer-Policy"] = "no-referrer"
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["Content-Security-Policy"] = (
            "default-src 'self'; media-src 'self' blob:; object-src 'none'; "
            "frame-ancestors 'none'; base-uri 'none'; form-action 'self'")
        if request.url.path.startswith("/v1/"):
            response.headers["Cache-Control"] = "private, no-store"
        return response

    @app.get("/health/live")
    def live():
        return {"ok": True}

    @app.get("/health/ready")
    def ready():
        if not db.metrics()["workers"]:
            raise HTTPException(503, "warming")
        return {"ok": True}

    @app.get("/metrics")
    def metrics():
        lines = [f"avabarg_{key} {value}\n" for key, value in db.metrics().items()]
        return Response("".join(lines), media_type="text/plain")

    @app.post("/v1/jobs/{mode}", status_code=202)
    async def submit(request: Request, mode: str):
        job = identity(request)
        if mode not in ("echo", "passage"):
            raise HTTPException(404, "mode")
        if request.headers.get("x-voice-consent") != "granted":
            raise HTTPException(403, "consent")
        if request.headers.get("content-type") != "audio/wav":
            raise HTTPException(415, "wav")
        buf = bytearray()
        async for piece in request.stream():
            if len(buf)+len(piece)>MAX_BYTES:
                raise HTTPException(413, "duration")
            buf.extend(piece)
        try:
            validate(buf)
        except UnusableRecording as exc:
            raise HTTPException(422, str(exc)) from exc
        result = await run_in_threadpool(db.submit, job, mode, bytes(buf),
                                         request.client.host if request.client else "unknown")
        if result in {"full", "throttled"}:
            raise HTTPException(429, result, headers={"Retry-After":"15"})
        if result == "conflict":
            raise HTTPException(409, "conflict")
        return {"submission": result}

    @app.get("/v1/job")
    def status(request: Request):
        data = db.status(identity(request))
        if data is None:
            raise HTTPException(404, "expired")
        return data

    @app.get("/v1/job/audio")
    def output(request: Request):
        data = db.audio(identity(request))
        if not data:
            raise HTTPException(404, "unavailable")
        # Download managers can take over an audio attachment mid-fetch. Let
        # the web player request raw PCM and wrap it in a local WAV instead.
        if request.headers.get("accept") == "application/octet-stream":
            return Response(data[44:], media_type="application/octet-stream",
                            headers={"Vary": "Accept"})
        return Response(data, media_type="audio/wav", headers={"Vary": "Accept"})

    @app.delete("/v1/job", status_code=204)
    def delete(request: Request):
        db.drop(identity(request))
        return Response(status_code=204)

    @app.get("/")
    def home():
        return FileResponse(ASSETS / "index.html")

    @app.get("/type.woff2")
    def font():
        return FileResponse(ROOT / "docs/vazirmatn.woff2", media_type="font/woff2")

    @app.get("/prompt.pcm")
    def sample():
        return FileResponse(ROOT / "docs/prompt.pcm", media_type="application/octet-stream")

    app.mount("/studio", StaticFiles(directory=ASSETS), name="studio")
    return app


app = create_app()
