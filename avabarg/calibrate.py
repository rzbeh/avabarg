"""Fine-tune the speech model's final stop classifier on aligned, authorized audio."""
import argparse
import copy
import json
from pathlib import Path

import numpy as np
import soundfile as sf
import torch
from safetensors.torch import save_file
from torch.nn.functional import binary_cross_entropy_with_logits

from .engine import Narrator, RATE, REV, reference


@torch.no_grad()
def extract(narrator, prompt, audio, text):
    """Teacher-force one utterance. Position T predicts the first frame beyond the clip."""
    signal, sr = sf.read(audio, dtype="float32")
    if sr != RATE or signal.ndim != 1 or not RATE // 2 <= len(signal) <= RATE * 8:
        raise ValueError(f"Expected a 0.5–8s mono 24 kHz target: {audio}")
    if not np.isfinite(signal).all() or np.std(signal) < 0.001:
        raise ValueError(f"Invalid or silent target: {audio}")
    read = narrator.front.call
    groups = read("phrases", read("normalize", text))
    phones = [p for g in groups for p in narrator.phonemes(g["words"], {})]
    ids = narrator.vocab.encode(" ".join(phones).replace("1", ""))
    if not 1 <= len(ids) <= 18 or 0 in ids:
        raise ValueError(f"Use one short, accurately transcribed clause: {text}")

    model = narrator.tts
    lm = model.flow_lm
    voice = model._encode_audio(reference(prompt).unsqueeze(0))
    words = lm.conditioner(torch.tensor([ids], dtype=torch.long))
    prefix = torch.cat([lm.bos_before_voice, voice, words], dim=1)
    raw = model.mimi.encode_to_latent(torch.from_numpy(signal)[None, None, :])
    latents = (raw - lm.emb_mean) / lm.emb_std
    shifted = torch.cat([lm.bos_emb.view(1, 1, -1), latents], dim=1)
    features = lm.backbone(lm.input_linear(shifted), prefix, shifted, model_state=None)[0]
    labels = torch.zeros(features.shape[0])
    labels[-1] = 1
    return features, labels


def read_pairs(path, narrator):
    rows = {"train": [], "dev": []}
    targets = set()
    for line in path.read_text(encoding="utf-8-sig").splitlines():
        if not line.strip():
            continue
        item = json.loads(line)
        audio, prompt = [(path.parent / item[key]).resolve() for key in ("audio", "prompt")]
        if audio == prompt or audio in targets:
            raise ValueError("Use distinct prompt and target files, and unique targets.")
        targets.add(audio)
        rows[item["split"]].append(extract(narrator, prompt, audio, item["text"]))
    if not all(rows.values()):
        raise ValueError("Provide separate train and dev rows.")
    return rows


def fit(head, rows, epochs, lr):
    def loss(split):
        # Each utterance has equal weight regardless of its length.
        return torch.stack([binary_cross_entropy_with_logits(head(x).squeeze(-1), y)
                            for x, y in rows[split]]).mean()

    head.requires_grad_(True)
    initial = copy.deepcopy(head.state_dict())
    best = copy.deepcopy(initial)
    best_epoch = 0
    optimizer = torch.optim.AdamW(head.parameters(), lr=lr, weight_decay=0)
    with torch.no_grad():
        baseline = lowest = float(loss("dev"))
    for epoch in range(1, epochs+1):
        optimizer.zero_grad()
        train = loss("train")
        anchor = sum((p - initial[name]).square().sum() for name, p in head.named_parameters())
        (train + 0.01 * anchor).backward()
        torch.nn.utils.clip_grad_norm_(head.parameters(), 1.0, error_if_nonfinite=True)
        optimizer.step()
        with torch.no_grad():
            dev = float(loss("dev"))
        print(f"epoch {epoch:03}  train {train.item():.6f}  dev {dev:.6f}")
        if dev < lowest:
            best, lowest, best_epoch = copy.deepcopy(head.state_dict()), dev, epoch
    head.load_state_dict(best)
    return {"base_dev_bce": baseline, "best_dev_bce": lowest, "selected_epoch": best_epoch}


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--manifest", type=Path, required=True)
    p.add_argument("--consent", action="store_true", required=True,
                   help="I have permission to train on the listed recordings.")
    p.add_argument("--out", type=Path, required=True)
    p.add_argument("--epochs", type=int, default=12)
    p.add_argument("--lr", type=float, default=0.0001)
    args = p.parse_args()
    if args.out.suffix != ".safetensors" or args.out.exists() or args.out.with_suffix(".json").exists():
        p.error("Choose a new output path ending in .safetensors")
    if args.epochs < 1 or not 0 < args.lr <= 0.01:
        p.error("Use positive epochs and a learning rate up to 0.01.")
    narrator = Narrator()
    narrator.tts.requires_grad_(False)
    rows = read_pairs(args.manifest, narrator)
    head = narrator.tts.flow_lm.out_eos
    report = fit(head, rows, args.epochs, args.lr)
    report["examples"] = {k: len(v) for k, v in rows.items()}
    print(report)
    save_file(head.state_dict(), str(args.out), metadata={"base_revision": REV})
    args.out.with_suffix(".json").write_text(json.dumps(report, indent=2), encoding="utf-8")


if __name__ == "__main__":
    main()
