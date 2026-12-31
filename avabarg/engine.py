"""CPU PyTorch inference. All model files are pinned. No remote Python is executed at load time."""
import math
import os
import tempfile
from pathlib import Path

import numpy as np
import sentencepiece as spm
import soundfile as sf
import torch
import yaml
from huggingface_hub import snapshot_download
from pocket_tts import TTSModel
from safetensors import safe_open
from scipy.signal import correlate, resample_poly
from transformers import T5ForConditionalGeneration

from .frontend import Frontend

RATE = 24000
SPEECH = "mehdi-hf/pocket-tts-farsi-v2"
REV = "134cad15209415c2973f713a5c4c400b95f9bb02"
PHONETICS = "mehdi-hf/Homo-GE2PE-Persian-HF"
PH_REV = "333a361068c01cf649877574d8b8b809a7834251"


def checkpoint(folder, repo, revision, files):
    """Offline bundles mirror the pinned model repositories."""
    local = os.environ.get("AVABARG_MODELS")
    if local:
        return (Path(local) / folder).resolve(strict=True)
    return Path(snapshot_download(repo, revision=revision, allow_patterns=files))


def reference(path):
    with sf.SoundFile(path) as source:
        sr = source.samplerate
        if source.channels > 8 or not 8000 <= sr <= 192000:
            raise ValueError("Use a standard mono or stereo recording.")
        x = source.read(sr * 30, dtype="float32", always_2d=True).mean(axis=1)
    if not np.isfinite(x).all() or len(x) < 2 * sr:
        raise ValueError("Record at least two seconds of clear speech.")
    x -= x.mean()
    peak = np.max(np.abs(x))
    active = np.flatnonzero(np.abs(x) > max(0.002, 0.04 * peak))
    if len(active) < sr * 0.1 or active[-1] - active[0] < sr * 1.5:
        raise ValueError("Too little audible speech.")
    start = max(0, active[0] - sr // 10)
    clip = x[start:min(start + 5 * sr, active[-1] + sr // 10)]
    factor = math.gcd(sr, RATE)
    clip = resample_poly(clip, RATE//factor, sr//factor)
    return torch.from_numpy(clip * min(8.0, 0.82 / peak)).float()[None, :]


def polish(samples):
    y = np.asarray(samples, dtype=np.float32).copy()
    if not np.isfinite(y).all():
        raise ValueError("Invalid synthesis output")
    live = np.flatnonzero(np.abs(y) > max(0.001, 0.015 * np.abs(y).max()))
    if not len(live):
        return np.zeros(0, dtype=np.float32)
    y = y[max(0, live[0] - 960):live[-1] + 1920]
    n = min(192, len(y)//2)
    fade = np.linspace(0, 1, n)
    y[:n] *= fade
    y[-n:] *= fade[::-1]
    return y


def replay_score(prompt, audio):
    """Peak normalized correlation with the prompt onset, independent of gain."""
    frames = prompt[:len(prompt)//240*240].reshape(-1, 240)
    active = np.flatnonzero((frames**2).mean(axis=1) > (0.03*np.abs(prompt).max())**2)
    if not len(active):
        return 0.0
    start = active[0]*240
    a = prompt[start:start+16560].astype(np.float64)
    b = audio[:45360].astype(np.float64)
    if len(a) < 12000 or len(a) > len(b):
        return 0.0
    sums = np.cumsum(np.r_[0.0, b*b])
    energy = sums[len(a):] - sums[:-len(a)]
    score = correlate(b, a, mode="valid") / np.sqrt(energy * (a @ a) + 1e-16)
    return max(0.0, float(score.max()))


class Narrator:
    def __init__(self, threads=4):
        torch.set_num_threads(threads)
        self.front = Frontend()
        root = checkpoint("torch", SPEECH, REV, [
            "model.yaml", "model.safetensors", "tokenizer_ph.model"])
        cfg = yaml.safe_load((root / "model.yaml").read_text(encoding="utf-8"))
        cfg["weights_path"] = (root / "model.safetensors").as_posix()
        vocab = (root / "tokenizer_ph.model").as_posix()
        cfg["flow_lm"]["lookup_table"]["tokenizer_path"] = vocab
        self.vocab = spm.SentencePieceProcessor(model_file=vocab)
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp) / "model.yaml"
            path.write_text(yaml.safe_dump(cfg), encoding="utf-8")
            self.tts = TTSModel.load_model(config=path).eval()
        g2p_dir = checkpoint("g2p", PHONETICS, PH_REV, ["*.json", "*.safetensors"])
        # Keep tied encoder/decoder embeddings. Transformers 5 preserves the
        # distinct LM head stored in this particular checkpoint.
        self.g2p = T5ForConditionalGeneration.from_pretrained(g2p_dir).eval()

    def load_stop_head(self, path):
        with safe_open(str(path), framework="pt", device="cpu") as file:
            if (file.metadata() or {}).get("base_revision") != REV:
                raise ValueError("Stop classifier was trained on another checkpoint.")
            tensors = {k: file.get_tensor(k) for k in ("bias", "weight")}
        if not all(torch.isfinite(v).all() for v in tensors.values()):
            raise ValueError("Invalid stop classifier")
        self.tts.flow_lm.out_eos.load_state_dict(tensors)

    def phonemes(self, words, lexicon):
        # The ByT5 input is raw UTF-8 bytes offset by three, without EOS.
        phrase = " ".join(words)
        for beams, spelling in [(3, phrase), (5, phrase.replace("\u200c", ""))]:
            ids = torch.tensor([[b+3 for b in spelling.encode()]])
            out = self.g2p.generate(input_ids=ids, attention_mask=torch.ones_like(ids),
                                    num_beams=beams, max_new_tokens=215, early_stopping=True)
            raw = bytes(t-3 for t in out[0].tolist() if 3 <= t < 259).decode(errors="replace")
            phones = self.front.call("convert", raw)
            if len(phones) == len(words) and all(phones) and "\ufffd" not in raw:
                return self.front.call("restore", words, phones, lexicon)
        if len(words) == 1 and words[0] in lexicon:
            return [lexicon[words[0]]]
        if len(words) == 1 and "\u200c" in words[0]:
            parts = [w for w in words[0].split("\u200c") if w]
            if parts:
                return self.phonemes(parts, lexicon)
        if len(words) < 2:
            raise ValueError("Please provide a phonetic spelling for " + words[0])
        mid = len(words)//2
        return self.phonemes(words[:mid], lexicon) + self.phonemes(words[mid:], lexicon)

    @torch.no_grad()
    def synthesize(self, text, audio_path, pronunciations="", seed=42, progress=None):
        """Render one full passage and return audio plus a per-segment audit trail."""
        torch.manual_seed(seed)
        read = self.front.call
        normalized = read("normalize", text)
        lexicon = read("dictionary", pronunciations)
        prompt = reference(audio_path)
        state = self.tts.get_state_for_audio_prompt(prompt)
        segments = []
        groups = read("phrases", normalized)
        for index, group in enumerate(groups):
            if progress:
                progress("phonetics", index, len(groups))
            ph = self.phonemes(group["words"], lexicon)
            costs = [len(self.vocab.encode(p.replace("1", ""))) for p in ph]
            segments.extend(read("plan", ph, costs, group["gap"]))
        chunks = []
        for i, segment in enumerate(segments):
            phrase = segment["text"]
            ids = self.vocab.encode(phrase)
            if 0 in ids or not 0 < len(ids) <= 18:
                raise ValueError("Unknown phoneme or invalid phrase length: " + phrase)
            limit = math.ceil((len(ids)/3 + 2) * 12.5) * 1920
            for attempt in range(3):
                if progress:
                    progress("synthesizing", i, len(segments))
                audio = self.tts.generate_audio(state, phrase, copy_state=True,
                                                frames_after_eos=4).flatten().cpu().numpy()
                y = polish(audio)
                if replay_score(prompt[0].numpy(), y) > 0.48:
                    if attempt == 2:
                        raise ValueError("Possible replay of the reference. Try another recording.")
                    continue
                if len(y) > max(0.16, 0.075 * len(phrase.split())) * RATE and len(audio) < limit:
                    break
            else:
                if len(y) < 0.16 * RATE:
                    raise ValueError("Empty segment. Try a different recording.")
                segment["review"] = True
            segment.update(attempts=attempt+1, seconds=round(len(y)/RATE, 3))
            chunks.append(y)
            if i+1 < len(segments):
                chunks.append(np.zeros(round(RATE*segment["gap"]), np.float32))
        audio = np.concatenate(chunks)
        audio *= 0.94 / np.max(np.abs(audio))
        return audio, dict(normalized=normalized, seed=seed, seconds=round(len(audio)/RATE, 3),
                           segments=segments)
