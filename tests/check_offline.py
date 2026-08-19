# -*- coding: utf-8 -*-
"""Verification de bout en bout, sans tray : moteur + textclean + preuve hors-ligne.

Ce script charge un vrai modele : il n'est pas ramasse par pytest (nom
volontairement hors du motif test_*), lance-le a la main.

Usage : python tests/check_offline.py [--engine kyutai|kokoro|pocket]
Force HF_HUB_OFFLINE et bloque toute connexion sortante non-loopback au
niveau socket : si la synthèse aboutit, aucune donnée n'est sortie de la machine.
"""
import argparse, json, os, sys, threading, time

os.environ["NO_TORCH_COMPILE"] = "1"
os.environ["HF_HUB_DISABLE_SYMLINKS"] = "1"
os.environ["HF_HUB_OFFLINE"] = "1"
os.environ["TRANSFORMERS_OFFLINE"] = "1"

HERE = os.path.dirname(os.path.abspath(__file__))
APP_DIR = os.path.join(os.path.dirname(HERE), "app")
sys.path.insert(0, APP_DIR)

# ---- garde-fou réseau : toute connexion sortante non-locale échoue + est loguée
import socket as _socket
_real_connect = _socket.socket.connect
VIOLATIONS = []


def _guarded_connect(self, addr):
    host = addr[0] if isinstance(addr, tuple) else str(addr)
    if host not in ("127.0.0.1", "::1", "localhost"):
        VIOLATIONS.append(repr(addr))
        raise OSError(f"[garde réseau] connexion sortante bloquée : {addr!r}")
    return _real_connect(self, addr)


_socket.socket.connect = _guarded_connect

parser = argparse.ArgumentParser()
parser.add_argument("--engine", default=None)
args = parser.parse_args()

import numpy as np
import soundfile as sf

from textclean import clean_text

from configio import load_config

CFG = load_config()
if args.engine:
    CFG["engine"] = args.engine

SHORT = ("J'ai corrigé le bug dans le module d'authentification. Le endpoint "
         "/api/users renvoyait un timeout quand le cache Redis était vide.")

LONG = """## Résumé des changements

J'ai refactorisé le module `auth.py` pour utiliser un cache **Redis** partagé :

- Le endpoint `/api/users` utilise maintenant un TTL de 300 secondes.
- Ajout d'un fallback vers PostgreSQL avec un retry exponentiel.
- Les WebSockets se reconnectent automatiquement après un timeout.

```python
def get_user(user_id: int) -> User:
    return cache.get_or_fetch(user_id)
```

Les tests unitaires passent avec pytest : quarante-deux tests, zéro échec. 🎉
Attention, le rate limiting reste fixé à cent requêtes par minute dans
config.yaml. Voir https://example.com/docs pour les détails. Ensuite, il
faudra surveiller la consommation mémoire du worker, car le garbage
collector de Python peut être capricieux avec les objets volumineux. Enfin,
pense à mettre à jour la documentation d'installation, notamment la section
sur les variables d'environnement et le fichier .env.example qui n'était
plus à jour depuis la version deux point trois."""

metrics = {"engine": CFG["engine"], "offline": True}

print("=== textclean sur texte type Claude Code ===")
cleaned_long = clean_text(LONG)
print(cleaned_long, "\n")

t0 = time.perf_counter()
from engines import load_engine
engine = load_engine(CFG)
metrics["load_s"] = round(time.perf_counter() - t0, 2)

stop = threading.Event()
for name, text in (("short", clean_text(SHORT)), ("long", cleaned_long)):
    t1 = time.perf_counter()
    first = None
    chunks = []
    for c in engine.synthesize_stream(text, stop):
        if first is None:
            first = round(time.perf_counter() - t1, 2)
        chunks.append(c)
    synth = time.perf_counter() - t1
    audio = np.concatenate(chunks)
    dur = len(audio) / engine.sr
    sf.write(os.path.join(HERE, f"out_{name}.wav"), audio, engine.sr)
    metrics[name] = {"first_chunk_s": first, "synth_s": round(synth, 2),
                     "audio_s": round(dur, 2), "rtf": round(synth / dur, 3)}

import torch
if torch.cuda.is_available():
    metrics["vram_reserved_mb"] = int(torch.cuda.max_memory_reserved() // 2**20)
metrics["network_violations"] = VIOLATIONS
print(json.dumps(metrics, indent=2, ensure_ascii=False))
print("\nOK — synthèse hors-ligne réussie, aucune connexion sortante."
      if not VIOLATIONS else "\nATTENTION : connexions sortantes détectées !")
