# Engine bake-off

Why Kyutai is the default engine, measured rather than guessed.

Three candidates read the **same French text with English technical terms**
(`endpoint`, `PostgreSQL`, `config.yaml`, `rate limiting`) — the exact kind of
text this app exists to read aloud. Each run records load time, time to first
audio chunk, real-time factor and VRAM, on an RTX 5060 Ti / CUDA 12.8.

## Results

| Engine | Load | First chunk | RTF | VRAM | WER vs source | Verdict |
|---|---|---|---|---|---|---|
| **Kyutai TTS 1.6B** (en_fr) | 3.7 s | **0.92 s** | 0.44 | 4.2 GB | 0.183 | **kept as default** — the only natively bilingual one: English terms come out in English |
| Kokoro-82M | 1.3 s | 1.32 s | **0.05** | **1.2 GB** | **0.171** | kept as a lightweight option — but English terms get a French accent |
| Chatterbox Multilingual | 9.9 s | 18.1 s | 1.01 | 3.8 GB | 0.207 | rejected — 18 s before the first sound is unusable for a hotkey |

RTF = synthesis time / audio duration, so lower is faster than real time.
WER is measured by transcribing each output with Whisper large-v3-turbo and
comparing to the source text: it catches mangled technical terms, but it is a
proxy, not a verdict on naturalness — hence the listening page below.

Raw numbers: `samples/*_metrics.json` and `samples/judge_results.json`.

## Listen for yourself

Open [`ecoute.html`](ecoute.html) in a browser (in French) — it plays the
generated samples side by side with the numbers.

## Reproducing

Each engine gets its own virtual environment, because their dependency pins
conflict (that is also why they are not in `requirements.txt`):

```powershell
# one venv per engine, e.g. for Kyutai
python -m venv bakeoff\kyutai\.venv
bakeoff\kyutai\.venv\Scripts\pip install torch torchaudio --index-url https://download.pytorch.org/whl/cu128
bakeoff\kyutai\.venv\Scripts\pip install moshi soundfile
bakeoff\kyutai\.venv\Scripts\python bakeoff\kyutai\test_kyutai.py --voice unmute-prod-website/developpeuse-3.wav --tag dev3

# same idea with kokoro / chatterbox, then score them all:
bakeoff\judge\.venv\Scripts\pip install faster-whisper
bakeoff\judge\.venv\Scripts\python bakeoff\judge\transcribe.py
```

`pocket/clone_test.py` is the voice-cloning probe; it needs a recording of
your own voice and writes git-ignored samples. See
[`../voices/README.md`](../voices/README.md).

The source text is [`testtext_fr.txt`](testtext_fr.txt) — swap it for your own
if your day-to-day text looks different, and the ranking may well change.
