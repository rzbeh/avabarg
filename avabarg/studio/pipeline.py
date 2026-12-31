"""One process owns one speech recognizer and one non-reentrant PyTorch model."""
from hashlib import sha256
from io import BytesIO
from pathlib import Path
import re
from time import perf_counter

import numpy as np
import sherpa_onnx
from scipy.signal import resample_poly

from avabarg.engine import Narrator, checkpoint
from .audio import RATE, validate, pack, UnusableRecording

ASR = "Reza2kn/Shenava-Koochik-v1.0-sherpa-onnx"
ASR_REV = "8ec923790853cc3e516cbca048dfb8a5b10592d5"
ASR_SHA = "6a564b5541920ce1c37bbc91d22e4b3a6838648b9b327eb88997e8db1f90950d"
PASSAGE = Path(__file__).resolve().parents[2] / "docs" / "passage.txt"


def select_prompt(x):
    """Choose a continuous five-second window. Penalize clipping and quiet frames."""
    if not np.isfinite(x).all() or np.std(x) < 0.002:
        raise UnusableRecording("quiet")
    hop = RATE//50
    frames = x[:len(x)//hop*hop].reshape(-1, hop)
    rms = np.sqrt(np.mean(frames**2, axis=1))
    active = rms > max(0.003, 0.13 * np.quantile(rms, 0.95))
    clipped = np.mean(abs(frames) >= 0.995, axis=1)
    if active.sum() < 40 or clipped.mean() > 0.1:
        raise UnusableRecording("level")
    length = min(len(frames), 250)
    score = np.convolve(active.astype(float) - 8*clipped, np.ones(length), mode="valid")
    start = int(score.argmax()) * hop
    end = start + length*hop
    return x[start:end], {
        "start_s": round(start/RATE, 3), "duration_s": length/50,
        "clipped_fraction": round(float(clipped.mean()), 5),
        "active_fraction": round(float(active.mean()), 3),
    }


def words(s):
    return re.findall(r"[آ-غف-يپچژگکی۰-۹0-9]+", s.replace("ي","ی").replace("ك","ک").replace("‌"," "))


def compare(expected, heard):
    """Levenshtein edit script over Persian words. Neither side is human ground truth."""
    a, b = words(expected), words(heard)
    if max(len(a), len(b)) > 600:
        raise UnusableRecording("too_long")
    cost = [list(range(len(b)+1))]
    for i, word in enumerate(a, 1):
        row = [i]
        for j, other in enumerate(b, 1):
            row.append(min(cost[-1][j]+1, row[-1]+1, cost[-1][j-1]+(word != other)))
        cost.append(row)
    changes = []
    i, j = len(a), len(b)
    while i or j:
        if i and j and cost[i][j] == cost[i-1][j-1] + (a[i-1]!=b[j-1]):
            if a[i-1] != b[j-1]:
                changes.append([a[i-1], b[j-1]])
            i, j = i-1, j-1
        elif i and cost[i][j] == cost[i-1][j]+1:
            changes.append([a[i-1], ""])
            i -= 1
        else:
            changes.append(["", b[j-1]])
            j -= 1
    return {"words": len(a), "edits": len(changes), "changes": changes[::-1]}


def render_pcm(samples):
    return pack(np.rint(np.clip(samples, -1, 1)*32767).astype("<i2").tobytes())


class Pipeline:
    def __init__(self, threads=2):
        bundle = checkpoint("asr", ASR, ASR_REV, ["model.onnx", "tokens.txt"])
        digest = sha256()
        with (bundle/"model.onnx").open("rb") as f:
            while chunk := f.read(2**20):
                digest.update(chunk)
        if digest.hexdigest() != ASR_SHA:
            raise RuntimeError("Speech recognizer failed integrity check")
        self.asr = sherpa_onnx.OfflineRecognizer.from_nemo_ctc(
            model=str(bundle/"model.onnx"), tokens=str(bundle/"tokens.txt"), num_threads=threads)
        self.narrator = Narrator(threads=threads)

    def transcribe(self, samples):
        stream = self.asr.create_stream()
        stream.accept_waveform(16000, resample_poly(samples, 2, 3).astype(np.float32))
        self.asr.decode_stream(stream)
        return re.sub(r"[،.،؟!]+", lambda m: m[0][0], stream.result.text).strip()

    def run(self, payload, mode="echo", notify=lambda *args: None):
        if mode not in {"echo", "passage"}:
            raise ValueError("Unknown mode")
        start = perf_counter()
        validate(payload)
        samples = np.frombuffer(payload, dtype="<i2", offset=44).astype(np.float32)/32768
        samples -= samples.mean()
        prompt, quality = select_prompt(samples)
        notify("transcribing", 0, 1)
        transcript = self.transcribe(samples)
        if not words(transcript):
            raise UnusableRecording("speech")
        target = transcript if mode == "echo" else PASSAGE.read_text(encoding="utf-8")
        before_tts = perf_counter()
        prompt_wav = render_pcm(prompt)
        best = None
        for draw in range(2):
            audio, report = self.narrator.synthesize(
                target, BytesIO(prompt_wav), seed=42+draw, progress=notify)
            notify("checking", 0, 1)
            decoded = self.transcribe(audio)
            check = compare(report["normalized"], decoded)
            flagged = sum(bool(part.get("review")) for part in report["segments"])
            score = (check["edits"], flagged)
            if best is None or score < best[0]:
                best = score, audio, report, decoded, check
            # Bound the second draw to short clips with a material mismatch.
            if len(samples) > 12*RATE or mode != "echo" or (not check["edits"] and not flagged):
                break
        (_, flagged), audio, report, decoded, check = best
        return render_pcm(audio), {
            "mode": mode, "transcript": transcript, "target": target,
            "readback": decoded, "comparison": check, "reference": quality,
            "source_s": round(len(samples)/RATE, 2), "output_s": report["seconds"],
            "segments": len(report["segments"]), "review": flagged,
            "draws": draw+1, "seed": report["seed"],
            "asr_s": round(before_tts-start, 3), "processing_s": round(perf_counter()-start, 3),
        }
