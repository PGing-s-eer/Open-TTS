# -*- coding: utf-8 -*-
"""Juge STT : transcrit chaque wav de samples/ et compare au texte source."""
import difflib, json, re, sys
from pathlib import Path

from faster_whisper import WhisperModel

ROOT = Path(__file__).resolve().parents[1]
SAMPLES = ROOT / "samples"
SOURCE = (ROOT / "testtext_fr.txt").read_text(encoding="utf-8").strip()


def norm(text):
    text = text.lower()
    text = re.sub(r"[^\w\s]", " ", text, flags=re.UNICODE)
    return [w for w in text.split() if w]


def wer(ref, hyp):
    sm = difflib.SequenceMatcher(a=ref, b=hyp)
    hits = sum(b.size for b in sm.get_matching_blocks())
    return round(1 - hits / max(len(ref), 1), 3)


model = WhisperModel("large-v3-turbo", device="cpu", compute_type="int8")
ref = norm(SOURCE)
results = {}
for wav in sorted(SAMPLES.glob("*.wav")):
    segments, info = model.transcribe(str(wav), language="fr", beam_size=5)
    text = " ".join(s.text.strip() for s in segments)
    (SAMPLES / (wav.stem + "_transcript.txt")).write_text(text, encoding="utf-8")
    hyp = norm(text)
    results[wav.name] = {"wer_vs_source": wer(ref, hyp), "duration_s": round(info.duration, 1)}
    print(f"\n=== {wav.name} (WER {results[wav.name]['wer_vs_source']}) ===\n{text}")

(SAMPLES / "judge_results.json").write_text(json.dumps(results, indent=2), encoding="utf-8")
print("\n" + json.dumps(results, indent=2))
