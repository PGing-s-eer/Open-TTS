# -*- coding: utf-8 -*-
"""Moteurs TTS : Kyutai (défaut, bilingue FR/EN) et Kokoro (léger).

Interface commune : .sr (int) et .synthesize_stream(text, stop_event)
qui yield des chunks numpy float32 mono à la fréquence .sr.
"""
import os
import queue
import re
import threading

os.environ.setdefault("NO_TORCH_COMPILE", "1")
os.environ.setdefault("HF_HUB_DISABLE_SYMLINKS", "1")

import numpy as np

from textclean import split_sentences


APP_DIR = os.path.dirname(os.path.abspath(__file__))
VOICES_DIR = os.path.join(os.path.dirname(APP_DIR), "voices")


def list_voice_files():
    """Noms des enregistrements disponibles dans voices/ (wav, mp3, flac)."""
    try:
        names = sorted(f for f in os.listdir(VOICES_DIR)
                       if f.lower().endswith((".wav", ".mp3", ".flac", ".ogg")))
    except OSError:
        names = []
    return names


def resolve_voice_path(voice_path):
    """Localise un enregistrement de voix : chemin absolu, voices/, puis app/.

    Lève FileNotFoundError avec un message actionnable si rien ne correspond,
    car c'est l'erreur la plus courante à la première utilisation du clonage.
    """
    if os.path.isabs(voice_path):
        if os.path.exists(voice_path):
            return voice_path
        raise FileNotFoundError("voix introuvable : %s" % voice_path)
    for base in (VOICES_DIR, APP_DIR):
        candidate = os.path.join(base, voice_path)
        if os.path.exists(candidate):
            return candidate
    available = list_voice_files()
    raise FileNotFoundError(
        "voix %r introuvable dans %s. %s\n"
        "Ajoute un enregistrement avec : python scripts/add_voice.py <fichier>"
        % (voice_path, VOICES_DIR,
           ("Disponibles : " + ", ".join(available)) if available
           else "Le dossier est vide."))


class _Cancelled(Exception):
    pass


class KyutaiEngine:
    """Kyutai TTS 1.6B en_fr via moshi — streaming frame par frame (80 ms)."""

    def __init__(self, voice="unmute-prod-website/developpeuse-3.wav",
                 cfg_coef=2.0, temp=0.6):
        import torch
        from moshi.models.loaders import CheckpointInfo
        from moshi.models.tts import DEFAULT_DSM_TTS_REPO, TTSModel

        self._torch = torch
        checkpoint_info = CheckpointInfo.from_hf_repo(DEFAULT_DSM_TTS_REPO)
        self.model = TTSModel.from_checkpoint_info(
            checkpoint_info, n_q=32, temp=temp,
            device=torch.device("cuda" if torch.cuda.is_available() else "cpu"))
        self.sr = int(self.model.mimi.sample_rate)
        self._voice_path = self.model.get_voice_path(voice)
        self._attrs = self.model.make_condition_attributes(
            [self._voice_path], cfg_coef=cfg_coef)

    def synthesize_stream(self, text, stop_event):
        # Découpe en groupes pour borner chaque appel generate()
        for group in split_sentences(text, max_len=500):
            if stop_event.is_set():
                return
            q = queue.Queue()

            def worker():
                def on_frame(frame):
                    if stop_event.is_set():
                        raise _Cancelled()
                    if (frame != -1).all():
                        pcm = self.model.mimi.decode(
                            frame[:, 1:, :]).detach().cpu().numpy()
                        q.put(np.clip(pcm[0, 0], -1.0, 1.0).astype(np.float32))
                try:
                    entries = self.model.prepare_script([group], padding_between=1)
                    with self.model.mimi.streaming(1):
                        self.model.generate([entries], [self._attrs],
                                            on_frame=on_frame)
                except _Cancelled:
                    pass
                except Exception as e:
                    q.put(e)
                finally:
                    q.put(None)

            t = threading.Thread(target=worker, daemon=True)
            t.start()
            while True:
                item = q.get()
                if item is None:
                    break
                if isinstance(item, Exception):
                    raise item
                yield item
            t.join(timeout=5)


_FR_HINTS = re.compile(
    r"\b(le|la|les|un|une|des|est|sont|dans|pour|avec|que|qui|mais|donc|"
    r"pas|plus|fichier|erreur|jai|j'ai|cest|c'est|été|être|fait|voir|si|au|du)\b",
    re.I)
_EN_HINTS = re.compile(
    r"\b(the|is|are|was|were|this|that|with|for|and|but|have|has|been|"
    r"file|error|now|then|should|would|can|will|of|to|in|it)\b", re.I)


def guess_lang(text):
    fr = len(_FR_HINTS.findall(text))
    en = len(_EN_HINTS.findall(text))
    return "en" if en > fr else "fr"


class KokoroEngine:
    """Kokoro-82M — très léger. Choix de la voix FR/EN par détection de langue."""

    def __init__(self, voice_fr="ff_siwis", voice_en="af_heart", speed=1.0):
        import torch
        from kokoro import KModel, KPipeline

        device = "cuda" if torch.cuda.is_available() else "cpu"
        model = KModel(repo_id="hexgrad/Kokoro-82M").to(device).eval()
        self._pipes = {
            "fr": KPipeline(lang_code="f", model=model, repo_id="hexgrad/Kokoro-82M"),
            "en": KPipeline(lang_code="a", model=model, repo_id="hexgrad/Kokoro-82M"),
        }
        self._voices = {"fr": voice_fr, "en": voice_en}
        self.speed = speed
        self.sr = 24000

    def synthesize_stream(self, text, stop_event):
        lang = guess_lang(text)
        pipe = self._pipes[lang]
        for gs, ps, audio in pipe(text, voice=self._voices[lang],
                                  speed=self.speed):
            if stop_event.is_set():
                return
            a = audio.detach().cpu().numpy() if hasattr(audio, "detach") \
                else np.asarray(audio)
            yield a.astype(np.float32)


class PocketEngine:
    """Pocket TTS (Kyutai) — clonage de voix local, 100 % CPU (zéro VRAM).

    La voix est clonée depuis un fichier audio (wav/mp3) : nécessite d'avoir
    accepté les conditions sur huggingface.co/kyutai/pocket-tts et d'être
    connecté (hf auth login) pour télécharger les poids du clonage (une fois).
    """

    def __init__(self, voice_path="my_voice.wav", language="french_24l"):
        from pocket_tts import TTSModel
        voice_path = resolve_voice_path(voice_path)
        self.model = TTSModel.load_model(language=language)
        self.sr = int(self.model.sample_rate)
        self._state = self.model.get_state_for_audio_prompt(voice_path)

    def synthesize_stream(self, text, stop_event):
        for group in split_sentences(text, max_len=400):
            if stop_event.is_set():
                return
            gen = self.model.generate_audio_stream(self._state, group)
            try:
                for chunk in gen:
                    if stop_event.is_set():
                        return
                    a = chunk.detach().cpu().numpy() if hasattr(chunk, "detach") \
                        else np.asarray(chunk)
                    yield a.astype(np.float32)
            finally:
                gen.close()


def load_engine(cfg):
    name = cfg.get("engine", "kyutai").lower()
    if name == "kokoro":
        return KokoroEngine(voice_fr=cfg.get("kokoro_voice_fr", "ff_siwis"),
                            voice_en=cfg.get("kokoro_voice_en", "af_heart"),
                            speed=float(cfg.get("speed", 1.0)))
    if name == "pocket":
        return PocketEngine(voice_path=cfg.get("pocket_voice", "my_voice.wav"),
                            language=cfg.get("pocket_language", "french_24l"))
    return KyutaiEngine(voice=cfg.get("kyutai_voice",
                                      "unmute-prod-website/developpeuse-3.wav"),
                        cfg_coef=float(cfg.get("kyutai_cfg", 2.0)),
                        temp=float(cfg.get("kyutai_temp", 0.6)))
