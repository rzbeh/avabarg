# آوابرگ · Avabarg

Persian narration from a short, authorized reference recording. Noncommercial evaluation prototype.

## Python 3.11

Install a CPU build of PyTorch 2.8, then run the following in this repository.

```sh
python -m pip install -r requirements.txt
python -m avabarg --consent --reference voice.wav --file docs/passage.txt --out narration.wav
```

Only use a voice with permission. The output WAV is synthetic speech. Check the accompanying JSON report and listen to the result before sharing it.

Built on [Mehdi Allahyari's Pocket-TTS Farsi v2](https://huggingface.co/mehdi-hf/pocket-tts-farsi-v2) under [CC BY-NC 4.0](https://creativecommons.org/licenses/by-nc/4.0/), [Homo-GE2PE](https://huggingface.co/mehdi-hf/Homo-GE2PE-Persian-HF) and the [Persian Pocket TTS fork](https://github.com/mallahyari/pocket-tts). This project provides inference and Persian reading logic. The pretrained weights are unchanged.
