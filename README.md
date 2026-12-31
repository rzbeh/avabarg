# آوابرگ · Avabarg Voice Studio

**One Persian recording in. A transcript and a new reading in the speaker’s voice out.**

[Open Voice Studio](https://avabarg.streamlit.app/) · [System design](architecture/DESIGN.md) · [CI runs](https://github.com/rzbeh/avabarg/actions/workflows/studio.yml?query=branch%3Avoice-studio) · [Original custom-text demo](https://rzbeh.github.io/avabarg/)

<div dir="rtl">

در [استودیوی آوابرگ](https://avabarg.streamlit.app/) صدای خودتان یا گوینده‌ای را که برای شبیه‌سازی صدا اجازه داده ضبط کنید یا یک فایل صوتی بدهید. برای شروع، یک جملهٔ ۵ تا ۱۰ ثانیه‌ای کافی است. با زدن «بازخوانی» صدا برای پردازش به سرور فرستاده می‌شود. آماده شدن مدل در اولین اجرا ممکن است چند دقیقه طول بکشد. روی A ضبط اصلی و روی B بازخوانی مصنوعی را بشنوید.

برای شنیدن **متنی تازه با همان صدا** گزینهٔ داستان یک‌دقیقه‌ای را بزنید. برای آزمایش با متن دلخواه تیم هوشا، [نسخهٔ متنی](https://rzbeh.github.io/avabarg/) هم در دسترس است. نمونه برای ارزیابی غیرتجاری است.

[شنیدن صدای مرجع](https://raw.githubusercontent.com/rzbeh/avabarg/voice-studio/architecture/reference.mp3) · [شنیدن داستان ۵۸ ثانیه‌ای](https://raw.githubusercontent.com/rzbeh/avabarg/voice-studio/architecture/story.mp3) · [دفترچهٔ اجرای مدل](VoiceStudio.ipynb)

</div>

[![Avabarg studio with a Persian recorder and an A/B cassette player](architecture/studio.png)](architecture/comparison.png)

[Mobile layout](architecture/mobile.png) · [Transcript and A/B comparison](architecture/comparison.png)

## Listen before installing

The reference asks «خوب حالا فهیمه و آزاده کجا رفتن؟». The story starts with a date and the names مریم, سام and شیراز. It exercises new words, prices and percentages with the same speaker prompt.

| Recording | Duration | Inspect |
| --- | ---: | --- |
| [A · Public reference](https://raw.githubusercontent.com/rzbeh/avabarg/voice-studio/architecture/reference.mp3) | 4.94 s | [Source and attribution](https://huggingface.co/mehdi-hf/pocket-tts-farsi-v2#one-sentence-female-voice) |
| [B · Generated from its transcript](https://raw.githubusercontent.com/rzbeh/avabarg/voice-studio/architecture/echo.mp3) | 2.26 s | [Two candidates, seven words](architecture/echo.json) |
| [B · A new story in one request](https://raw.githubusercontent.com/rzbeh/avabarg/voice-studio/architecture/story.mp3) | 58.00 s | [Persian passage](docs/passage.txt) · [Word differences](architecture/story.json) |

## Run it

**Try it online** — [Open the public studio](https://avabarg.streamlit.app/). Record or upload a short, clear Persian clip and press **بازخوانی**. The server loads the models. If the app has gone to sleep, wake it and allow a few minutes for the first request. Use authorized voices only.

**Streamlit Community Cloud** — [Open the deployment form](https://share.streamlit.io/deploy?repository=rzbeh%2Favabarg&branch=voice-studio&mainModule=cloud%2Fapp.py) with GitHub access to this repository. Select Python **3.12** for the pinned CPU wheel, use the `voice-studio` branch and `cloud/app.py`, and choose public visibility. The resulting `streamlit.app` URL is the one to share with reviewers. Only the deployer needs the form. [Cloud design and test results](architecture/DESIGN.md#single-instance-cloud-demo)

**Full interface with Docker** — Install Docker with Compose and run the following commands. You can also [download the branch ZIP](https://github.com/rzbeh/avabarg/archive/refs/heads/voice-studio.zip), extract it and run just the last command in the extracted folder.

```sh
git clone --branch voice-studio --single-branch https://github.com/rzbeh/avabarg.git
cd avabarg
docker compose up --build
```

Open [localhost:8784](http://127.0.0.1:8784/). On first start, allow time for the containers and weights to download. [Readiness](http://127.0.0.1:8784/health/ready) returns 200 after the worker loads. Record or upload 2–75 seconds of one speaker, preview the clip, and press **بازخوانی** to confirm permission and start. Download the WAV or inspect the JSON report under **گزارش بازخوانی**.

**Notebook** — [View the notebook on GitHub](VoiceStudio.ipynb) or [open it in Colab](https://colab.research.google.com/github/rzbeh/avabarg/blob/voice-studio/VoiceStudio.ipynb). Run the first two cells on a CPU runtime and choose one authorized recording. The optional third cell uses it for the story. Colab runs the same inference pipeline directly, without the web server or Redis. Google processes uploads there. If Colab is unavailable, use Docker or the local Python runner.

**From Python** — After installing the [Python dependencies](architecture/DESIGN.md#reproducing-the-checks), use a WAV, FLAC or MP3 file. The runner writes a WAV and adjacent JSON file. Choose fresh output filenames.

```sh
python -m tools.revoice voice.wav --consent --out reading.wav
python -m tools.revoice voice.wav --consent --mode passage --out story.wav
```

The GitHub Pages site continues to serve the [original browser engine](TEXT_MODE.md) on `main`. Studio moves the model download to the worker. Its three primary weight files total about 930 MB before runtime dependencies. The browser receives only the interface, small listening examples and the current job’s result.

## System design

```mermaid
flowchart LR
    B["Browser<br/>Record or upload"] -->|"Bounded WAV"| A["Stateless<br/>FastAPI"]
    A <-->|"Submit, poll, delete"| R[("Redis<br/>Queue and expiring results")]
    R <-->|"Claim and renew"| W["CPU worker pool<br/>One job per process"]
    W --> P["Select speaker prompt"]
    W --> S["Shenava ASR<br/>Full recording"]
    S --> T["Persian normalization<br/>ByT5 and phrase planning"]
    P --> N["Pocket TTS<br/>PyTorch"]
    T --> N
    N --> C["Recognize output<br/>Compare words"]
    C -->|"WAV and report"| W
```

The browser generates a random token for each recording and uses it to submit, poll and cancel the job. The API validates the recording and acknowledges it immediately after admission. Workers keep the models in memory across jobs, so status checks stay independent of speech generation.

| Engineering problem | Implemented behavior | Evidence |
| --- | --- | --- |
| A person retries a slow upload | A matching token and payload reuse the existing job. A different payload returns 409 | [HTTP tests](tests/studio/test_service.py) |
| A worker dies or finishes after cancellation | Renewable leases, one recovery attempt and owner checks on every write prevent stale results | [Atomic Redis operations](avabarg/studio/queue.lua) |
| More jobs arrive than the machine can finish | Eight active slots by default, per-peer quota and HTTP 429 with a retry hint | [Concurrent submission probe](tools/queue_probe.py) |
| A minute of speech loses words across breaks | Token-aware phrase planning, bounded segment retries, replay detection and a second transcription | [Synthesis](avabarg/engine.py) · [Comparison](avabarg/studio/pipeline.py) |
| Speaker samples contain private data | No persistent voice volume, no transcript in metrics, short lifetimes and deletion after retrieval | [Retention and API contract](architecture/DESIGN.md#api-contract) |

Increase worker replicas with `docker compose up -d --scale worker=2` when memory and CPU permit. The [operations guide](architecture/DESIGN.md#capacity-and-operations) covers capacity estimates, service health, privacy, failure behavior and the work required for public hosting.

A local Redis test synchronized **32 submissions against eight slots**. Eight were admitted, 24 received backpressure, and four simulated consumers obtained eight distinct jobs. This tests queue behavior only. The Compose deployment uses one volatile Redis primary. It does not survive a broker restart.

## What the measurements show

Single warm runs on an Intel Core i5-13420H CPU with three worker threads. Processing includes recognition, synthesis and the readback check. Timings exclude model startup, queue wait and browser transfer. The shorter echo needed a second draw.

| Task | Input | Output | Segments | Processing | Word edits / target words |
| --- | ---: | ---: | ---: | ---: | ---: |
| [Short echo](architecture/echo.json) | 4.94 s | 2.26 s | 1 | 24.97 s | 0 / 7 |
| [New story](architecture/story.json) | 4.94 s | 58.00 s | 23 | 109.93 s | 7 / 163 |
| [Long echo](architecture/long.json) | 58.18 s | 56.42 s | 20 | 171.61 s | 12 / 161 |

The [Linux CI run](https://github.com/rzbeh/avabarg/actions/runs/52983339040) built both images, passed 18 Python and 3 JavaScript tests, and completed the same short echo in 3.89 seconds on the hosted runner. These are individual measurements on different machines. They should not be used as a latency guarantee.

The long echo uses a [synthetic input](docs/example.mp3) and yields [this re-reading](https://raw.githubusercontent.com/rzbeh/avabarg/voice-studio/architecture/long.mp3). The two long jobs answer different questions. Story mode starts with a known script. Echo mode starts with whatever the recognizer heard, including mistakes.

**Listen to the difference.** The short echo matches all seven recognized words but speaks faster and changes the question’s intonation. In the story, the readback transcribes زند as زن. A mismatch can come from recognition, synthesis or tokenization. The same recognizer helps select short candidates and checks the output, so this comparison cannot establish independent accuracy or speaker similarity. There is no held-out, multi-speaker listening study yet.

## Model provenance and adaptation

This project uses pretrained Persian checkpoints. The work in this repository covers the inference pipeline, shared Persian text rules, reference selection, synthesis checks, service design, evaluation and interface. The [PyTorch adaptation experiment](avabarg/calibrate.py) trains the end-of-speech classifier with the rest of the model frozen. Its small synthetic development run retained the original weights. The demo uses the published checkpoints. See [training instructions and upstream credits](TEXT_MODE.md).

- [Shenava Koochik via sherpa-onnx](https://huggingface.co/Reza2kn/Shenava-Koochik-v1.0-sherpa-onnx) for recognition.
- [Homo-GE2PE Persian](https://huggingface.co/mehdi-hf/Homo-GE2PE-Persian-HF) for phonemes.
- [Pocket TTS Farsi v2](https://huggingface.co/mehdi-hf/pocket-tts-farsi-v2) with the [Persian PyTorch fork](https://github.com/mallahyari/pocket-tts) for speech. The weights carry [CC BY-NC 4.0](https://creativecommons.org/licenses/by-nc/4.0/). Commercial deployment needs separate permission or another compatible model.
- The public prompt comes from the model card’s Common Voice evaluation example. The other audio examples are synthetic. [Vazirmatn](https://github.com/rastikerdar/vazirmatn) is bundled under the [SIL Open Font License](docs/OFL.txt).
