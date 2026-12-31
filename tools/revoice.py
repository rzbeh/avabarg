"""Run the same inference pipeline with no network service or job queue."""
import argparse
import json
from pathlib import Path


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("source", type=Path, help="One authorized recording (WAV, FLAC or MP3)")
    parser.add_argument("--mode", choices=("echo", "passage"), default="echo")
    parser.add_argument("--out", type=Path, default=Path("synthetic.wav"))
    parser.add_argument("--threads", type=int, default=2)
    parser.add_argument("--consent", required=True, action="store_true",
                        help="I have permission to clone this voice")
    args = parser.parse_args()
    report_path = args.out.with_suffix(".json")
    if args.out.suffix.lower() != ".wav" or args.out.exists() or report_path.exists():
        parser.error("Choose a fresh .wav path for the output and adjacent JSON report.")

    import math
    import numpy as np
    import soundfile as sf
    from scipy.signal import resample_poly
    from avabarg.studio.audio import RATE, MAX_SECONDS
    from avabarg.studio.pipeline import Pipeline, render_pcm

    with sf.SoundFile(args.source) as f:
        rate = f.samplerate
        if not 8000 <= rate <= 96000 or not 1 <= f.channels <= 8:
            parser.error("Use a mono or stereo recording sampled at 8 to 96 kHz.")
        x = f.read(rate*MAX_SECONDS+1, dtype="float32", always_2d=True).mean(axis=1)
    if not 2*rate <= len(x) <= MAX_SECONDS*rate or not np.isfinite(x).all():
        parser.error("Use a recording between 2 and 75 seconds.")
    factor = math.gcd(rate, RATE)
    pcm = render_pcm(resample_poly(x, RATE//factor, rate//factor))
    print("Loading models…", flush=True)
    pipeline = Pipeline(args.threads)

    def progress(stage, index, total):
        print(f"{stage} {index+1}/{total}", flush=True)

    audio, report = pipeline.run(pcm, args.mode, progress)
    with args.out.open("xb") as f:
        f.write(audio)
    with report_path.open("x", encoding="utf-8") as f:
        json.dump(report, f, indent=2, ensure_ascii=False)


if __name__ == "__main__":
    main()
