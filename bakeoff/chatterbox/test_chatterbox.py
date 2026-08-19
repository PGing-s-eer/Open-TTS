# -*- coding: utf-8 -*-
"""Bake-off Chatterbox Multilingual : language_id=fr, mesures load/VRAM/RTF."""
import json, os, re, subprocess, time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SAMPLES = ROOT / "samples"
PID = os.getpid()


def gpu_mb():
    try:
        out = subprocess.run(
            ["nvidia-smi", "--query-compute-apps=pid,used_memory",
             "--format=csv,noheader,nounits"],
            capture_output=True, text=True, timeout=10).stdout
        for line in out.strip().splitlines():
            parts = [p.strip() for p in line.split(",")]
            if len(parts) == 2 and parts[0] == str(PID):
                return int(parts[1])
    except Exception:
        pass
    return 0


def split_sentences(text, max_len=280):
    sents = re.split(r"(?<=[.!?:])\s+", text)
    groups, cur = [], ""
    for s in sents:
        if cur and len(cur) + len(s) + 1 > max_len:
            groups.append(cur)
            cur = s
        else:
            cur = (cur + " " + s).strip()
    if cur:
        groups.append(cur)
    return groups


metrics = {"model": "chatterbox-multilingual", "language_id": "fr"}

t0 = time.perf_counter()
import numpy as np
import soundfile as sf
import torch
from chatterbox.mtl_tts import ChatterboxMultilingualTTS
metrics["import_s"] = round(time.perf_counter() - t0, 2)
metrics["cuda_available"] = torch.cuda.is_available()
metrics["torch"] = torch.__version__

t1 = time.perf_counter()
model = ChatterboxMultilingualTTS.from_pretrained(device="cuda")
metrics["load_s"] = round(time.perf_counter() - t1, 2)
metrics["vram_after_load_mb"] = gpu_mb()

text = (ROOT / "testtext_fr.txt").read_text(encoding="utf-8").strip()
groups = split_sentences(text)
metrics["n_chunks"] = len(groups)

t2 = time.perf_counter()
first_chunk_s = None
waves = []
for g in groups:
    wav = model.generate(g, language_id="fr")
    if first_chunk_s is None:
        first_chunk_s = round(time.perf_counter() - t2, 2)
    waves.append(wav.squeeze(0).detach().cpu().numpy())
synth_s = time.perf_counter() - t2

audio = np.concatenate(waves)
audio_s = len(audio) / model.sr
sf.write(str(SAMPLES / "chatterbox_fr.wav"), audio, model.sr)

metrics.update({
    "sr": model.sr,
    "first_chunk_s": first_chunk_s,
    "synth_s": round(synth_s, 2),
    "audio_s": round(audio_s, 2),
    "rtf": round(synth_s / audio_s, 3),
    "vram_peak_mb": gpu_mb(),
    "vram_torch_alloc_mb": int(torch.cuda.max_memory_allocated() // 2**20) if torch.cuda.is_available() else 0,
    "vram_torch_reserved_mb": int(torch.cuda.max_memory_reserved() // 2**20) if torch.cuda.is_available() else 0,
})
(SAMPLES / "chatterbox_metrics.json").write_text(json.dumps(metrics, indent=2))
print(json.dumps(metrics, indent=2))
