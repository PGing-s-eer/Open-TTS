# -*- coding: utf-8 -*-
"""Bake-off Kyutai TTS 1.6B (en_fr) via moshi : mesures load/VRAM/RTF."""
import argparse, json, os, subprocess, time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SAMPLES = ROOT / "samples"
PID = os.getpid()

parser = argparse.ArgumentParser()
parser.add_argument("--voice", default="expresso/ex03-ex01_happy_001_channel1_334s.wav")
parser.add_argument("--tag", default="")
args = parser.parse_args()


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


metrics = {"model": "kyutai-tts-1.6b-en_fr", "voice": args.voice}

t0 = time.perf_counter()
import numpy as np
import soundfile as sf
import torch
from moshi.models.loaders import CheckpointInfo
from moshi.models.tts import DEFAULT_DSM_TTS_REPO, TTSModel
metrics["import_s"] = round(time.perf_counter() - t0, 2)
metrics["cuda_available"] = torch.cuda.is_available()

t1 = time.perf_counter()
checkpoint_info = CheckpointInfo.from_hf_repo(DEFAULT_DSM_TTS_REPO)
tts_model = TTSModel.from_checkpoint_info(
    checkpoint_info, n_q=32, temp=0.6, device=torch.device("cuda"))
metrics["load_s"] = round(time.perf_counter() - t1, 2)
metrics["vram_after_load_mb"] = gpu_mb()

text = (ROOT / "testtext_fr.txt").read_text(encoding="utf-8").strip()

t2 = time.perf_counter()
entries = tts_model.prepare_script([text], padding_between=1)
voice_path = tts_model.get_voice_path(args.voice)
condition_attributes = tts_model.make_condition_attributes(
    [voice_path], cfg_coef=2.0)

pcms = []
first_chunk = [None]


def _on_frame(frame):
    if (frame != -1).all():
        if first_chunk[0] is None:
            first_chunk[0] = round(time.perf_counter() - t2, 2)
        pcm = tts_model.mimi.decode(frame[:, 1:, :]).detach().cpu().numpy()
        pcms.append(np.clip(pcm[0, 0], -1, 1))


with tts_model.mimi.streaming(1):
    tts_model.generate([entries], [condition_attributes], on_frame=_on_frame)
synth_s = time.perf_counter() - t2

audio = np.concatenate(pcms, axis=-1)
sr = tts_model.mimi.sample_rate
audio_s = len(audio) / sr
tag = f"_{args.tag}" if args.tag else ""
sf.write(str(SAMPLES / f"kyutai_fr{tag}.wav"), audio, int(sr))

metrics.update({
    "sr": int(sr),
    "first_chunk_s": first_chunk[0],
    "synth_s": round(synth_s, 2),
    "audio_s": round(audio_s, 2),
    "rtf": round(synth_s / audio_s, 3),
    "vram_peak_mb": gpu_mb(),
    "vram_torch_alloc_mb": int(torch.cuda.max_memory_allocated() // 2**20) if torch.cuda.is_available() else 0,
    "vram_torch_reserved_mb": int(torch.cuda.max_memory_reserved() // 2**20) if torch.cuda.is_available() else 0,
})
(SAMPLES / f"kyutai_metrics{tag}.json").write_text(json.dumps(metrics, indent=2))
print(json.dumps(metrics, indent=2))
