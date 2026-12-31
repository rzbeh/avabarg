import argparse
import json
from pathlib import Path

import soundfile as sf

from .engine import Narrator, RATE


def main():
    p = argparse.ArgumentParser(description="Generate Persian speech locally")
    p.add_argument("--reference", type=Path, required=True)
    p.add_argument("--consent", required=True, action="store_true",
                   help="I am authorized to synthesize this voice.")
    src = p.add_mutually_exclusive_group(required=True)
    src.add_argument("--text")
    src.add_argument("--file", type=Path)
    p.add_argument("--pronunciations", type=Path)
    p.add_argument("--seed", type=int, default=42)
    p.add_argument("--stop-head", type=Path)
    p.add_argument("--out", type=Path, default=Path("narration.wav"))
    args = p.parse_args()
    text = args.text if args.text is not None else args.file.read_text(encoding="utf-8")
    lexicon = args.pronunciations.read_text(encoding="utf-8") if args.pronunciations else ""
    if args.out.suffix.lower() != ".wav" or args.out.resolve() == args.reference.resolve():
        p.error("Use a separate .wav output file.")
    model = Narrator()
    if args.stop_head:
        model.load_stop_head(args.stop_head)
    audio, report = model.synthesize(text, args.reference, lexicon, args.seed)
    sf.write(args.out, audio, RATE, subtype="PCM_16")
    args.out.with_suffix(".json").write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    print(args.out, report["seconds"], "seconds")
    if any(s.get("review") for s in report["segments"]):
        print("Review flagged segments in the accompanying JSON report.")


if __name__ == "__main__":
    main()
