# Inside Voice Studio

[Overview and listening examples](../README.md) · [HTTP](../avabarg/studio/api.py) · [Queue transitions](../avabarg/studio/queue.lua) · [Worker](../avabarg/studio/worker.py) · [Pipeline](../avabarg/studio/pipeline.py)

## One request from a phone

The browser uses the Web Audio decoder to mix channels and resample to 24 kHz. The player and waveform run locally. A 75-second request carries at most 3,600,044 bytes. The API accepts a narrow WAV format so it never has to run a general-purpose media decoder on an uploaded file. The browser limits encoded files to 30 MiB before decoding. A compact but very long input can still consume browser memory while decoding.

```mermaid
sequenceDiagram
    participant U as Browser
    participant A as FastAPI
    participant Q as Redis
    participant W as Speech worker
    U->>U: Preview and confirm voice rights
    U->>A: POST /v1/jobs/echo with audio and random token
    A->>Q: Validate admission and enqueue atomically
    alt New or matching live job
        Q-->>A: accepted or duplicate
        A-->>U: 202
    else Mismatch or limit reached
        A-->>U: 409 or 429
    end
    W->>Q: Claim oldest waiting job with a new lease
    loop Until complete or cancelled
        W->>Q: Renew owner lease and publish stage
        U->>A: GET /v1/job
        A->>Q: Read state
        A-->>U: Current stage and progress
    end
    W->>Q: Check owner, remove input, store result with TTL
    U->>A: GET /v1/job
    A->>Q: Read completed report
    A-->>U: Transcript and word differences
    U->>A: GET /v1/job/audio
    A->>Q: Read audio
    A-->>U: PCM or WAV
    U->>A: DELETE /v1/job
    A->>Q: Remove result and queue references
```

The browser uses one random 32-byte capability per job. It must be kept secret. The API derives a Redis key from its SHA-256 digest. A second digest covers the mode and payload for idempotency. The same token and same request return the existing job as long as its record exists. Two people submitting identical speech with distinct tokens create isolated jobs. No cross-user prompt cache exists.

### API contract

Send `Authorization: Bearer <64 lowercase hex digits>` on every job request. The POST also requires `Content-Type: audio/wav` and `X-Voice-Consent: granted`. Tokens stay out of paths and query strings. Acknowledging permission cannot establish ownership of a voice.

| Endpoint | Contract |
| --- | --- |
| `POST /v1/jobs/echo` | Re-read the transcript. 2–75 seconds, mono little-endian signed PCM16, 24 kHz, 44-byte WAV header |
| `POST /v1/jobs/passage` | Same audio contract. Read [a fixed Persian story](../docs/passage.txt) using the new recording as the reference |
| `GET /v1/job` | State, percentage, queue rank if waiting, report if complete. Missing or expired jobs return 404 |
| `GET /v1/job/audio` | WAV by default. With `Accept: application/octet-stream` return the same samples without the header for browser playback |
| `DELETE /v1/job` | Idempotent removal, 204. A running inference operation stops at a later checkpoint |
| `GET /health/live` | HTTP process is up |
| `GET /health/ready` | Redis is reachable and at least one worker checked in within 30 seconds |
| `GET /metrics` | Prometheus text, counts only. No token, speech, transcript or speaker labels |

Invalid media yields 413, 415 or 422. A changed body or mode for a retained token yields 409. A full queue or an exhausted per-peer quota yields 429 with a retry hint. Redis exceptions yield 503. HTTP retries reuse the capability. A lost response after insertion does not enqueue a second job. A new submission following deletion can reuse a token, so the browser generates a fresh one for every user action.

## Scheduling guarantees

One Redis primary serializes transitions in Lua. The job hash contains the state and audio. A sorted set orders waiting work by a sequence number. Another tracks running leases against Redis time. A third enforces the overall active deadline. Submission and claim reap expired entries. These scripts use multiple related keys and require a single primary.

| Event | Protection | Observable consequence |
| --- | --- | --- |
| Two API replicas receive a retry | Compare the request digest before rate limiting | One queue entry, `duplicate_total` increases |
| Workers claim concurrently | Atomic pop, owner creation and lease registration | One current owner per job |
| A worker dies mid-sentence | Renew every 8 s, lease expires after 45 s | A subsequent claim or submission requeues the job once |
| A stalled worker resumes | Check both owner and lease before every write | It cannot overwrite the replacement worker's result |
| The second lease also expires | Stop at two claims | Terminal `worker_lost` and prompt removal |
| The user cancels | Remove hash and all queue indexes | Late writes fail, even after resubmission under the same token |
| A browser disappears | Input deadline of 25 min, finished result lifetime of 10 min | Input is also removed as soon as the job completes |
| Redis restarts | Persistence disabled for voice privacy | Job state is lost. The client must start over |

Execution can repeat after lease expiry. Only the current owner can commit a result. Cancellation cannot interrupt a running native kernel immediately. Admission capacity counts waiting and leased jobs. It does not include terminal audio waiting to expire.

## Inference path

1. **Select a prompt.** Subtract the DC offset. Score contiguous five-second windows using 20 ms frames above a relative loudness threshold and penalize clipped samples. Shorter clips use their whole available window. Reject near-silence and widespread clipping. The prompt is for one speaker, with no diarization.
2. **Recognize the entire utterance.** Resample to 16 kHz and run pinned Shenava CTC with sherpa-onnx. The recognizer's model digest is checked at startup. Log neither the clip nor its text.
3. **Plan the Persian reading.** Expand dates, money and times with the [shared text frontend](../docs/reading.js). ByT5 generates phonemes. Retry alignment when half-spaces change the number of words. Use the model tokenizer and dynamic programming to fit phrases within 18 tokens while accounting for pauses and ezafe.
4. **Condition and render.** [PyTorch](../avabarg/engine.py) encodes the selected prompt once per candidate. Each segment starts with a copy of the conditioning state. Reject suspected prompt replay using normalized cross-correlation with the audible onset. Bound local retries at three attempts. Fade edges and insert punctuation pauses.
5. **Listen again.** Recognize the synthetic result and compute a word edit script against the normalized target. For echo inputs up to 12 seconds, a mismatch or flagged segment triggers one second candidate. Prefer fewer edits, then fewer flagged segments. Ties keep the first candidate. Longer jobs and passage mode draw once to bound CPU work.

The second recognition can repeat the first recognizer's errors. Optimizing for that recognizer can also favor a flatter or faster reading. The report gives a reviewer exact differences to listen for. A speaker-similarity evaluation would need an independent speaker encoder and human comparisons on authorized, held-out speakers.

## Single-instance cloud demo

[The Streamlit entry point](../cloud/app.py) reuses the cassette interface, audio conversion and Python inference pipeline. The browser sends the confirmed recording through Streamlit’s component channel. A single worker thread keeps the models warm across sessions. Each tab holds its own job handle. The instance admits up to three jobs including the running one and accepts at most six new submissions per session per minute. Queue state is volatile. Restarting the instance interrupts unfinished requests.

This deployment runs without a separate Redis service. It uses the deadlines and cancellation checks in [the cloud worker](../cloud/engine.py). The tab requests removal after receiving the result. The job object clears its result at the ten-minute deadline if the tab disappears. The hosting platform controls transport and session state. Use only recordings authorized for processing by the cloud host.

The [Linux browser check](https://github.com/rzbeh/avabarg/actions/runs/52989158036) launched Streamlit with the cloud requirements, uploaded the public reference, obtained the seven-word transcript, played the synthetic reading and downloaded 2.263 seconds of mono WAV. The server process reached 2,053,620 KiB peak resident memory (1.96 GiB). This measures one short request on a GitHub runner. Actual host memory availability, cold starts and longer recordings may differ. The [workflow](../.github/workflows/community.yml) fails if the server process exceeds 2,500 MiB in that test.

Use Linux x86-64 and Python 3.12 with [the cloud requirements](../cloud/requirements.txt). A cold worker downloads the checkpoints once when the first recording is submitted. The browser receives no model files. A suspended cloud instance may need to load the models again.

## Capacity and operations

```sh
docker compose up --build -d
docker compose logs -f worker
docker compose up -d --scale worker=2
curl http://127.0.0.1:8784/health/ready
curl http://127.0.0.1:8784/metrics
docker compose down
```

The API has no model dependencies at runtime. Each worker loads one set of weights, runs a single job, and keeps its models warm. This avoids concurrent mutation of the PyTorch random seed and the QuickJS context. A named volume shares the download cache. Each process still needs its own working memory.

| Setting | Default | Consequence |
| --- | --- | --- |
| `CPU_THREADS` | 2 | Per worker. Measure contention before adding replicas |
| `QUEUE_CAPACITY` | 8 | Active jobs across all workers. Raise only after checking the deadline and Redis memory |
| `SUBMITS_PER_MINUTE` | 6 | New jobs per hashed peer in a fixed 60 s window |
| `STUDIO_PORT` | 8784 | Host port on loopback only |
| `REDIS_URL` | Internal queue address in Compose | Use the same single primary for all replicas |

For a first estimate, worker demand equals arrival rate in jobs per second times average service seconds per job. Reserve headroom for slow recordings and the second draw. The observed 171.6-second long echo would give roughly 21 similar jobs per hour at continuous occupancy on that CPU. This is arithmetic from a single warm run. Measure throughput, queue wait and tail latency on a representative mix before setting a service objective. More API processes alone do not add synthesis capacity.

The Compose Redis limit is 256 MiB with no eviction. Eight maximum inputs consume about 27.5 MiB in sample payloads alone. Finished results, memory overhead, and request buffers need separate headroom. Monitor Redis used memory and rejected writes. An unavailable worker pool can still accept requests until the queue fills. Direct traffic only to ready instances. The 25-minute lifetime includes queue wait.

Before public hosting, add TLS, authenticated access, abuse handling, gateway-level body and request limits, metrics access control and trusted proxy configuration. The default ignores forwarded headers. A gateway may otherwise turn the per-peer quota into a shared limit. Redis is internal to the Compose network and has persistence disabled. Anyone with privileged access to the host can still read live process memory. A deployment needing durable work would need a different retention agreement and storage design.

## Reproducing the checks

Install Python 3.11, Git, Node 22.12+ and Docker. In an activated Python environment, from the repository root, run the following shell commands. Use a dedicated test Redis endpoint. Each integration test cleans up only its randomized prefix.

```sh
python -m pip install torch==2.8.0 --index-url https://download.pytorch.org/whl/cpu
python -m pip install -r requirements-studio.txt -r requirements-test.txt
docker run -d --rm --name avabarg-tests -p 127.0.0.1:16379:6379 redis:8-alpine redis-server --save "" --appendonly no
export TEST_REDIS_URL=redis://127.0.0.1:16379/0
python -m unittest discover -s tests -v
python -m unittest discover -s tests/studio -v
python -m tools.queue_probe
node --test tests/browser.mjs
docker stop avabarg-tests
```

On PowerShell set `$env:TEST_REDIS_URL='redis://127.0.0.1:16379/0'` in place of the export. The [GitHub workflow](../.github/workflows/studio.yml) also builds both images, submits the public prompt to the running API twice, checks the output waveform, deletes it and exercises the notebook runner.

The [broker probe](../tools/queue_probe.py) synchronizes 32 producers with independent peer identities at a barrier. Each sends 237,356 bytes. Four simulated consumers start only after admission finishes. On a local Redis 8 instance the probe observed 8 accepted, 24 full, 8 unique claims, 8 completions and 0 pending jobs. It exercises broker concurrency without running recognition or speech synthesis.
