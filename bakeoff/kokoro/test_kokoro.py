# -*- coding: utf-8 -*-
"""Bake-off Kokoro-82M : FR voice ff_siwis, mesures load/VRAM/RTF."""
import json, os, subprocess, time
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


metrics = {"model": "kokoro-82M", "voice": "ff_siwis"}

t0 = time.perf_counter()
import numpy as np
import soundfile as sf
import torch
from kokoro import KPipeline
metrics["import_s"] = round(time.perf_counter() - t0, 2)
metrics["cuda_available"] = torch.cuda.is_available()

t1 = time.perf_counter()
pipe = KPipeline(lang_code="f", repo_id="hexgrad/Kokoro-82M",
                 device="cuda" if torch.cuda.is_available() else "cpu")
metrics["load_s"] = round(time.perf_counter() - t1, 2)
metrics["vram_after_load_mb"] = gpu_mb()

text = (ROOT / "testtext_fr.txt").read_text(encoding="utf-8").strip()

t2 = time.perf_counter()
first_chunk_s = None
chunks = []
for gs, ps, audio in pipe(text, voice="ff_siwis"):
    if first_chunk_s is None:
        first_chunk_s = round(time.perf_counter() - t2, 2)
    a = audio.detach().cpu().numpy() if hasattr(audio, "detach") else np.asarray(audio)
    chunks.append(a)
synth_s = time.perf_counter() - t2

audio = np.concatenate(chunks)
audio_s = len(audio) / 24000
sf.write(str(SAMPLES / "kokoro_fr.wav"), audio, 24000)

metrics.update({
    "first_chunk_s": first_chunk_s,
    "synth_s": round(synth_s, 2),
    "audio_s": round(audio_s, 2),
    "rtf": round(synth_s / audio_s, 3),
    "vram_peak_mb": gpu_mb(),
    "vram_torch_alloc_mb": int(torch.cuda.max_memory_allocated() // 2**20) if torch.cuda.is_available() else 0,
    "vram_torch_reserved_mb": int(torch.cuda.max_memory_reserved() // 2**20) if torch.cuda.is_available() else 0,
})
(SAMPLES / "kokoro_metrics.json").write_text(json.dumps(metrics, indent=2))
print(json.dumps(metrics, indent=2))
