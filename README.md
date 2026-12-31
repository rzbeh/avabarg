# آوابرگ · Avabarg

[اجرای دمو در مرورگر](https://rzbeh.github.io/avabarg/) · [شنیدن خروجی ۵۸ ثانیه‌ای](https://rzbeh.github.io/avabarg/example.mp3) · [دفترچهٔ پایتون در کولب](https://colab.research.google.com/github/rzbeh/avabarg/blob/main/Avabarg.ipynb)

<div dir="rtl">

آوابرگ با دریافت نمونه‌صدای کوتاه، متن جدید فارسی را با صدای مشابه می‌خواند. برای آزمایش به حساب کاربری یا کلید سرویس نیاز ندارید. نمونهٔ آماده را می‌توانید پیش از دریافت مدل بشنوید.

### راهنمای آزمایش

۱. در [دمو](https://rzbeh.github.io/avabarg/) بین ۳ تا ۵ ثانیه صدا ضبط کنید، فایل بدهید یا «استفاده از صدای نمونه» را بزنید. از صدای یک نفر در محیط آرام استفاده کنید.

۲. متن دلخواهتان را وارد کنید یا «متن یک‌دقیقه‌ای» را انتخاب کنید. در «پیش‌نمایش خوانش»، شکل گفتاری تاریخ، ساعت، مبلغ و درصد را ببینید. برای اصلاح یک نام در بخش «تلفظ نام‌ها» می‌توانید مثلاً <bdi>هوشا=huSA</bdi> را وارد کنید.

۳. اجازهٔ استفاده از صدا را تأیید کنید و دکمهٔ «ساخت صدا» را بزنید. فایل‌های مدل در اولین اجرا حدود ۴۹۱ مگابایت حجم دارند. تا پایان ساخت فایل، صفحه را باز نگه دارید. پردازش در مرورگر انجام می‌شود و صدای شما و متن به سرور فرستاده نمی‌شود.

۴. خروجی را با صدای مرجع مقایسه کنید. [متن نمونه](docs/passage.txt) از تاریخ شمسی، ساعت، اسامی خاص، قیمت و تخفیف استفاده می‌کند. [گزارش اجرای نمونه](docs/example.json) آوانویسی و مدت هر بخش را نشان می‌دهد.

این نمونه برای ارزیابی غیرتجاری است. صدای خروجی مصنوعی است. از صدای خود یا گوینده‌ای استفاده کنید که اجازهٔ شبیه‌سازی صدایش را داده باشد.

</div>

## What the project implements

Avabarg is an independent inference and adaptation project built on existing Persian checkpoints. The public demo runs the published weights. There is no paid speech API or inference server.

- A shared [text frontend](docs/reading.js) expands Persian, Arabic and ASCII digits, currency amounts, percentages, decimals, clock times and numeric dates. Year-first and day-first dates are supported. Years below 1700 select Solar Hijri month names. The parser checks month and day ranges but does not check Solar Hijri leap years. Expand Latin words and unusual symbols in Persian first.
- The phonetic stage converts text with a ByT5 grapheme-to-phoneme model. A user lexicon handles specific names. Alignment retries cover mismatched word counts, including Persian half-spaces. The planner preserves punctuation pauses, uses the actual phoneme tokenizer, penalizes splits inside ezafe constructions and limits each unit to 18 tokens.
- One request encodes the speaker once, synthesizes short units, trims silent edges, fades joins and returns one 24 kHz mono WAV. Short, nonterminating or suspect segments get up to two retries. A normalized cross-correlation check compares the first 690 ms of audible reference speech to the opening of each generated segment. This can catch prompt replay but cannot certify word accuracy or speaker identity.
- The [browser engine](docs/inference.js) implements voice conditioning, SentencePiece BPE, FlowLM sampling, attention cache updates and streaming Mimi decoding in a Web Worker. It downloads pinned ONNX artifacts, checks SHA-256 digests, and caches model blocks if browser storage is available. The browser only requests static assets and public model files. No analytics, submitted recordings or prompts are stored by the application.
- The [Python runner](avabarg/engine.py) uses PyTorch and the Persian Pocket TTS fork. It reuses the text logic via QuickJS. Beam search in Python and greedy decoding in the browser, along with stochastic sampling, can produce different readings.

## Reproduce the sample

Use Python 3.11, Git and a virtual environment. The CPU wheel command below is for Linux and Windows. On macOS, install torch from the regular Python index.

```sh
git clone https://github.com/rzbeh/avabarg.git
cd avabarg
python -m venv .venv
# Linux / macOS
source .venv/bin/activate
# Windows PowerShell users can instead run .\.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
python -m pip install torch==2.8.0 --index-url https://download.pytorch.org/whl/cpu
python -m pip install -r requirements.txt
python -m unittest discover -s tests -v
```

Supply an authorized recording and a UTF-8 text file. The first launch downloads weights from Hugging Face. A matching JSON report is written next to the audio. Use a fresh output name for each render.

```sh
python -m avabarg --consent --reference voice.wav --file docs/passage.txt --out narration.wav
python -m avabarg --consent --reference voice.wav --text "امروز در تهران هوا آفتابی است." --out short.wav
```

For the bundled evaluation voice, use the same public WAV as the [reproducible CPU workflow](.github/workflows/torch.yml). On Windows use curl.exe.

```sh
curl -fLsS https://huggingface.co/mehdi-hf/pocket-tts-farsi-v2/resolve/134cad15209415c2973f713a5c4c400b95f9bb02/samples/prompt_short_sentence.wav -o reference.wav
python -m avabarg --consent --reference reference.wav --file docs/passage.txt --seed 42 --out example.wav
```

For custom pronunciations, add `--pronunciations names.txt` with one entry per line such as `هوشا=huSA` or `شیراز=SirAz`. The model uses A for آ, S for ش, C for چ, x for خ and q for ق or غ.

For the web app, serve the static directory with `python -m http.server 8000 --bind 127.0.0.1 --directory docs` and visit [localhost](http://127.0.0.1:8000). A recent desktop Chrome or Edge with enough memory for the model is recommended. The first load requires access to Hugging Face and its download CDN. Colab is a separate cloud alternative where Google processes any uploaded data.

## Evaluation

The included [sample](https://rzbeh.github.io/avabarg/example.mp3) is a compressed copy of one PyTorch CPU render. The source WAV was 58.183 seconds long across 23 automatically planned units, with a seed of 42. These figures describe a single render. Check the ending of each sentence, the tone of the questions, the date, ۸:۳۰, ۲۵۰٬۰۰۰ تومان and ۱۰ درصد. Short vowels, names, ezafe, sentence endings and delivery can vary. Noise and multiple speakers in a reference can reduce similarity. Exact word coverage and speaker similarity have not been independently measured.

## Optional stop classifier fine-tuning

The [calibration module](avabarg/calibrate.py) addresses early cutoffs and excessive continuation. It freezes the codec and transformer, feeds aligned target audio through the model with teacher forcing, then optimizes the 1,025 parameters of the end-of-speech classifier. It selects the lowest validation binary cross-entropy, including the base classifier as epoch zero. This only changes the stop decision. Evaluate pronunciation, repetition and similarity on additional speakers before adopting a checkpoint.

Use a private JSONL manifest with paths relative to the file. Each row needs a short reference and a different, accurately transcribed utterance from the same consenting speaker. Targets must be trimmed mono 24 kHz WAV clips of 0.5–8 seconds, one clause of at most 18 phoneme tokens. Split by speaker and keep the development set separate. The example paths illustrate the format.

```json
{"split":"train","prompt":"a/ref.wav","audio":"a/01.wav","text":"مریم و سام به شیراز رسیدند."}
{"split":"dev","prompt":"b/ref.wav","audio":"b/08.wav","text":"بوی بهار نارنج در هوا پیچیده بود."}
```

```sh
python -m avabarg.calibrate --manifest data/pairs.jsonl --consent --out stop.safetensors
python -m avabarg --reference voice.wav --file docs/passage.txt --consent --stop-head stop.safetensors --out adapted.wav
```

A local integration check used three synthetic training clips and one synthetic development clip for four epochs. Development loss did not improve, so epoch zero was retained. The test covered extraction, optimization, checkpoint selection, reload and synthesis. No resulting adaptation was deployed.

## Attribution

- [Pocket-TTS Farsi v2](https://huggingface.co/mehdi-hf/pocket-tts-farsi-v2) by mehdi-hf and the [mallahyari training fork](https://github.com/mallahyari/pocket-tts), based on [Kyutai Pocket TTS](https://github.com/kyutai-labs/pocket-tts). The Persian weights are [CC BY-NC 4.0](https://creativecommons.org/licenses/by-nc/4.0/). Obtain separate permission before commercial use.
- [Nimaone’s ONNX export](https://huggingface.co/Nimaone/pocket-tts-farsi-v2-onnx), same speech license. The browser reads the public graphs and constants directly. No model weights are committed here.
- [Homo-GE2PE](https://huggingface.co/MahtaFetrat/Homo-GE2PE-Persian) by Elnaz Rahmati et al., [Hugging Face packaging](https://huggingface.co/mehdi-hf/Homo-GE2PE-Persian-HF) under MIT.
- The bundled [prompt](docs/prompt.pcm) is the [model card's Common Voice evaluation prompt](https://huggingface.co/mehdi-hf/pocket-tts-farsi-v2#one-sentence-female-voice), repacked as signed little-endian 16-bit mono PCM at 24 kHz. The Persian passage and generated MP3 are demo material for noncommercial evaluation.
- [ONNX Runtime Web 1.23.2](https://www.npmjs.com/package/onnxruntime-web/v/1.23.2) under [MIT](docs/vendor/LICENSE) and [Vazirmatn](https://github.com/rastikerdar/vazirmatn) under the [SIL Open Font License](docs/OFL.txt).
