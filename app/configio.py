# -*- coding: utf-8 -*-
"""Lecture/écriture de app/config.json, avec repli sur config.example.json.

Un dépôt fraîchement cloné n'a pas de config.json (il est gitignoré, car il
contient les réglages personnels) : on démarre alors sur l'exemple fourni.
"""
import json
import os

APP_DIR = os.path.dirname(os.path.abspath(__file__))
CONFIG_PATH = os.path.join(APP_DIR, "config.json")
EXAMPLE_PATH = os.path.join(APP_DIR, "config.example.json")

DEFAULTS = {
    "engine": "kyutai",
    "hotkey": "ctrl+alt+j",
    "hotkey_suppress": False,
    "overlay": True,
    "overlay_position": "bottom-right",
    "overlay_scale": 1.0,
    "kyutai_voice": "unmute-prod-website/developpeuse-3.wav",
    "kyutai_cfg": 2.0,
    "kyutai_temp": 0.6,
    "kokoro_voice_fr": "ff_siwis",
    "kokoro_voice_en": "af_heart",
    "pocket_voice": "my_voice.wav",
    "pocket_language": "french_24l",
    "speed": 1.0,
    "port": 48952,
    "sounds": True,
    "auto_quit_minutes": 15,
    "auto_quit_warn_minutes": 3,
}


def _read(path):
    # utf-8-sig : tolère le marqueur BOM ajouté par le Bloc-notes Windows
    with open(path, encoding="utf-8-sig") as f:
        return json.load(f)


def load_config(logger=None):
    """Réglages effectifs : defaults <- config.example.json <- config.json."""
    cfg = dict(DEFAULTS)
    for path in (EXAMPLE_PATH, CONFIG_PATH):
        if not os.path.exists(path):
            continue
        try:
            cfg.update(_read(path))
        except Exception:
            if logger is not None:
                logger.exception("%s illisible, valeurs par defaut utilisees",
                                 os.path.basename(path))
    return cfg


def save_config(cfg):
    """Écrit config.json (écriture atomique : pas de fichier tronqué)."""
    tmp = CONFIG_PATH + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(cfg, f, indent=2, ensure_ascii=False)
        f.write("\n")
    os.replace(tmp, CONFIG_PATH)
    return CONFIG_PATH
