# -*- coding: utf-8 -*-
"""Clonage de voix avec Pocket TTS (french_24l) + échantillons de comparaison.

Usage : python bakeoff/pocket/clone_test.py [voices/my_voice.wav]

Les sorties (samples/clone_*.wav) contiennent une voix clonée : elles sont
git-ignorées, comme l'enregistrement source.
"""
import json, sys, time
from pathlib import Path

import numpy as np
import soundfile as sf

ROOT = Path(__file__).resolve().parents[1]
REPO = ROOT.parent
SAMPLES = ROOT / "samples"
VOICE = Path(sys.argv[1]) if len(sys.argv) > 1 else REPO / "voices" / "my_voice.wav"
if not VOICE.exists():
    sys.exit("enregistrement introuvable : %s (voir voices/README.md)" % VOICE)

# normalisation du niveau (pic à 0.7) — dans une copie, jamais sur l'original
a, sr = sf.read(str(VOICE), dtype="float32")
peak = float(np.max(np.abs(a)))
if peak < 0.5:
    a = a * (0.7 / peak)
    VOICE = SAMPLES / (VOICE.stem + "_normalized.wav")
    sf.write(str(VOICE), a, sr)
    print(f"niveau normalise (pic {peak:.3f} -> 0.7) -> {VOICE}")

PERSONNEL = ("Alors aujourd'hui, je vais te parler d'un projet qui me tient "
             "à cœur. L'idée, c'est de pouvoir sélectionner n'importe quel "
             "texte sur mon écran, appuyer sur un raccourci, et l'entendre lu "
             "à voix haute, directement sur ma machine. Ce qui est amusant, "
             "c'est que la voix que tu entends en ce moment, c'est la mienne "
             "— enfin, sa copie numérique. Est-ce que le résultat est "
             "convaincant ? Franchement, je suis curieux d'entendre ça.")

TECHNIQUE = (ROOT / "testtext_fr.txt").read_text(encoding="utf-8").strip()

from pocket_tts import TTSModel

metrics = {}
t0 = time.perf_counter()
model = TTSModel.load_model(language="french_24l")
metrics["load_s"] = round(time.perf_counter() - t0, 1)

t1 = time.perf_counter()
state = model.get_state_for_audio_prompt(str(VOICE))
metrics["voice_state_s"] = round(time.perf_counter() - t1, 1)

sys.path.insert(0, str(REPO / "app"))
from textclean import split_sentences

for name, text in (("personnel", PERSONNEL), ("technique", TECHNIQUE)):
    t2 = time.perf_counter()
    first = None
    chunks = []
    for group in split_sentences(text, max_len=400):
        for chunk in model.generate_audio_stream(state, group):
            if first is None:
                first = round(time.perf_counter() - t2, 1)
            c = chunk.numpy() if hasattr(chunk, "numpy") else np.asarray(chunk)
            chunks.append(c.astype("float32"))
    dt = time.perf_counter() - t2
    a = np.concatenate(chunks)
    dur = len(a) / model.sample_rate
    sf.write(str(SAMPLES / f"clone_{name}.wav"), a, model.sample_rate)
    metrics[name] = {"first_chunk_s": first, "synth_s": round(dt, 1),
                     "audio_s": round(dur, 1), "rtf": round(dt / dur, 2)}

print(json.dumps(metrics, indent=2))
