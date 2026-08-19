# -*- coding: utf-8 -*-
"""Prépare un enregistrement pour le clonage de voix (moteur « pocket »).

Le clonage de Pocket TTS ne demande aucun entraînement : le modèle lit
directement un court enregistrement et en déduit le timbre. Ce script se
contente donc de rendre cet enregistrement exploitable — mono, 24 kHz,
silences rognés, niveau normalisé — et de le déposer dans voices/.

Usage :
    python scripts/add_voice.py mon_enregistrement.mp3
    python scripts/add_voice.py enreg.wav --name alex --preview
    python scripts/add_voice.py --list
"""
import argparse
import json
import os
import re
import sys

import numpy as np
import soundfile as sf

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
VOICES_DIR = os.path.join(ROOT, "voices")
APP_DIR = os.path.join(ROOT, "app")
TARGET_SR = 24000
PEAK = 0.7
SILENCE_DB = -45.0        # seuil de rognage des silences de début/fin
MIN_S, IDEAL_MIN_S, IDEAL_MAX_S, MAX_S = 5.0, 25.0, 60.0, 120.0

PREVIEW_TEXT = ("Voici ma voix, clonée en local sur cette machine. "
                "Je peux maintenant écouter n'importe quel texte sélectionné "
                "à l'écran, sans qu'aucune donnée ne quitte l'ordinateur.")


def slugify(name):
    slug = re.sub(r"[^a-zA-Z0-9]+", "_", name).strip("_").lower()
    return slug or "voice"


def to_mono(audio):
    return audio if audio.ndim == 1 else audio.mean(axis=1)


def resample(audio, sr, target_sr):
    """Ré-échantillonne vers target_sr (torchaudio si dispo, sinon linéaire)."""
    if sr == target_sr:
        return audio, sr
    try:
        import torch
        import torchaudio
        t = torch.from_numpy(audio).float().unsqueeze(0)
        out = torchaudio.functional.resample(t, sr, target_sr)
        return out.squeeze(0).numpy(), target_sr
    except Exception:
        # repli sans torchaudio : suffisant pour un prompt de voix
        n = int(round(len(audio) * target_sr / float(sr)))
        x_old = np.linspace(0.0, 1.0, num=len(audio), endpoint=False)
        x_new = np.linspace(0.0, 1.0, num=n, endpoint=False)
        return np.interp(x_new, x_old, audio).astype(np.float32), target_sr


def trim_silence(audio, sr, threshold_db=SILENCE_DB):
    """Rogne les silences de début et de fin (fenêtres de 20 ms)."""
    win = max(1, int(sr * 0.02))
    frames = len(audio) // win
    if frames < 2:
        return audio
    energy = np.array([
        float(np.sqrt(np.mean(audio[i * win:(i + 1) * win] ** 2)) + 1e-12)
        for i in range(frames)])
    loud = 20.0 * np.log10(energy / max(float(np.max(energy)), 1e-12))
    voiced = np.flatnonzero(loud > threshold_db)
    if voiced.size == 0:
        return audio
    start = max(0, (voiced[0] - 2)) * win
    end = min(frames, voiced[-1] + 3) * win
    return audio[start:end]


def analyse(audio, sr):
    duration = len(audio) / float(sr)
    peak = float(np.max(np.abs(audio))) if len(audio) else 0.0
    rms = float(np.sqrt(np.mean(audio ** 2))) if len(audio) else 0.0
    return duration, peak, rms


def prepare(src, name=None, force=False):
    audio, sr = sf.read(src, dtype="float32", always_2d=False)
    audio = to_mono(np.asarray(audio, dtype=np.float32))
    raw_duration, raw_peak, raw_rms = analyse(audio, sr)
    print("source      : %s" % os.path.basename(src))
    print("              %.1f s, %d Hz, pic %.2f, RMS %.3f"
          % (raw_duration, sr, raw_peak, raw_rms))

    if raw_peak < 1e-4:
        sys.exit("ERREUR : l'enregistrement est silencieux.")

    audio = trim_silence(audio, sr)
    audio, sr = resample(audio, sr, TARGET_SR)
    peak = float(np.max(np.abs(audio)))
    if peak > 0:
        audio = np.clip(audio * (PEAK / peak), -1.0, 1.0)
    duration, _, rms = analyse(audio, sr)

    warnings = []
    if duration < MIN_S:
        sys.exit("ERREUR : %.1f s après rognage, c'est trop court "
                 "(minimum %.0f s, idéal %.0f-%.0f s de parole continue)."
                 % (duration, MIN_S, IDEAL_MIN_S, IDEAL_MAX_S))
    if duration < IDEAL_MIN_S:
        warnings.append("court (%.1f s) : le clone sera moins fidèle, "
                        "vise %.0f-%.0f s." % (duration, IDEAL_MIN_S, IDEAL_MAX_S))
    if duration > MAX_S:
        warnings.append("long (%.0f s) : au-delà d'une minute, l'analyse "
                        "ne gagne plus rien." % duration)
    if rms < 0.02:
        warnings.append("niveau très faible : ré-enregistre plus près du micro.")

    slug = slugify(name or os.path.splitext(os.path.basename(src))[0])
    os.makedirs(VOICES_DIR, exist_ok=True)
    dest = os.path.join(VOICES_DIR, slug + ".wav")
    if os.path.exists(dest) and not force:
        sys.exit("ERREUR : %s existe déjà (relance avec --force pour écraser)."
                 % dest)
    sf.write(dest, audio, sr, subtype="PCM_16")

    print("préparé     : mono, %d Hz, %.1f s, pic %.2f" % (sr, duration, PEAK))
    for w in warnings:
        print("attention   : " + w)
    print("écrit       : %s" % dest)
    return dest, slug


def make_preview(voice_file, text=PREVIEW_TEXT):
    """Synthétise un extrait avec la voix préparée (charge le modèle pocket)."""
    sys.path.insert(0, APP_DIR)
    from engines import PocketEngine
    import threading

    print("chargement du moteur pocket (première fois : téléchargement)…")
    engine = PocketEngine(voice_path=voice_file)
    chunks = list(engine.synthesize_stream(text, threading.Event()))
    if not chunks:
        print("aucun audio généré.")
        return None
    out = os.path.splitext(voice_file)[0] + "_preview.wav"
    sf.write(out, np.concatenate(chunks), engine.sr, subtype="PCM_16")
    print("extrait     : %s" % out)
    return out


def print_next_steps(slug):
    print("")
    print("Pour l'utiliser, dans app/config.json :")
    print(json.dumps({"engine": "pocket", "pocket_voice": slug + ".wav"},
                     indent=2, ensure_ascii=False))
    print("puis redémarre Open-TTS (ou ouvre « Réglages… » depuis l'icône).")


def main():
    parser = argparse.ArgumentParser(
        description="Prépare un enregistrement pour le clonage de voix.")
    parser.add_argument("source", nargs="?",
                        help="fichier audio à préparer (wav, mp3, flac, ogg)")
    parser.add_argument("--name", help="nom de la voix (défaut : nom du fichier)")
    parser.add_argument("--force", action="store_true",
                        help="écrase une voix existante du même nom")
    parser.add_argument("--preview", action="store_true",
                        help="génère un extrait audio avec la voix clonée")
    parser.add_argument("--list", action="store_true",
                        help="liste les voix déjà présentes dans voices/")
    args = parser.parse_args()

    if args.list:
        names = sorted(f for f in os.listdir(VOICES_DIR)
                       if f.lower().endswith(".wav")) \
            if os.path.isdir(VOICES_DIR) else []
        print("\n".join(names) if names else "(aucune voix dans voices/)")
        return

    if not args.source:
        parser.error("indique un fichier audio, ou utilise --list")
    if not os.path.exists(args.source):
        sys.exit("ERREUR : fichier introuvable : %s" % args.source)

    dest, slug = prepare(args.source, args.name, args.force)
    if args.preview:
        make_preview(dest)
    print_next_steps(slug)


if __name__ == "__main__":
    main()
