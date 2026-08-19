# -*- coding: utf-8 -*-
"""Open-TTS — lecture à voix haute de la sélection courante (Windows, 100% local).

Sélectionne du texte n'importe où, appuie sur le raccourci : lecture.
Nouvel appui pendant la lecture : stop. Icône tray : Stop / Quitter.
Relancer le programme quand il tourne déjà : extinction (toggle on/off).
Pastille à l'écran : grise = chargement, bleue = prêt, verte animée = lecture
(clic sur la pastille = stop). Pastille visible = appli allumée.
"""
import ctypes
import logging
import math
import os
import queue
import socket
import sys
import threading
import time

os.environ.setdefault("NO_TORCH_COMPILE", "1")
os.environ.setdefault("HF_HUB_DISABLE_SYMLINKS", "1")
os.environ.setdefault("HF_HUB_DISABLE_PROGRESS_BARS", "1")

# sous pythonw (pas de console), stdout/stderr sont None : les libs qui
# écrivent dessus (tqdm, warnings…) planteraient
if sys.stdout is None:
    sys.stdout = open(os.devnull, "w", encoding="utf-8")
if sys.stderr is None:
    sys.stderr = open(os.devnull, "w", encoding="utf-8")

APP_DIR = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, APP_DIR)

logging.basicConfig(
    filename=os.path.join(APP_DIR, "open_tts.log"), filemode="w",
    level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
log = logging.getLogger("open-tts")


import configio

CFG = configio.load_config(log)
PORT = int(CFG["port"])

# reglages dont la modification impose de recharger le modele
ENGINE_KEYS = frozenset((
    "engine", "kyutai_voice", "kyutai_cfg", "kyutai_temp", "kokoro_voice_fr",
    "kokoro_voice_en", "speed", "pocket_voice", "pocket_language"))

# ---------------------------------------------------------------- single instance
def try_toggle_existing():
    """Si une instance tourne déjà : lui demander de quitter, puis sortir."""
    try:
        with socket.create_connection(("127.0.0.1", PORT), timeout=1) as s:
            s.sendall(b"quit\n")
        return True
    except OSError:
        return False


if try_toggle_existing():
    sys.exit(0)

_server = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
_server.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
try:
    _server.bind(("127.0.0.1", PORT))
except OSError:
    sys.exit(0)  # course : une autre instance vient de prendre le port
_server.listen(2)

# netteté de la pastille sur écran haute densité
try:
    ctypes.windll.shcore.SetProcessDpiAwareness(1)
except Exception:
    pass

# ---------------------------------------------------------------- sons de feedback
import winsound


def chime(kind):
    if not CFG.get("sounds", True):
        return
    try:
        if kind == "ready":
            winsound.MessageBeep(winsound.MB_ICONASTERISK)
        elif kind == "error":
            winsound.MessageBeep(winsound.MB_ICONHAND)
    except Exception:
        pass


# ---------------------------------------------------------------- presse-papiers
import win32clipboard as wc
import win32con

user32 = ctypes.windll.user32


def _clip_get_text():
    for _ in range(10):
        try:
            wc.OpenClipboard()
            try:
                if wc.IsClipboardFormatAvailable(win32con.CF_UNICODETEXT):
                    return wc.GetClipboardData(win32con.CF_UNICODETEXT)
                return None
            finally:
                wc.CloseClipboard()
        except Exception:
            time.sleep(0.03)
    return None


def _clip_set_text(text):
    for _ in range(10):
        try:
            wc.OpenClipboard()
            try:
                wc.EmptyClipboard()
                wc.SetClipboardData(win32con.CF_UNICODETEXT, text)
                return True
            finally:
                wc.CloseClipboard()
        except Exception:
            time.sleep(0.03)
    return False


def _release_modifiers(kbd):
    """Envoie un relâchement explicite de tous les modificateurs.

    Évite l'état « Ctrl fantôme resté enfoncé » au niveau de Windows si un
    événement de relâchement a été perdu (bug classique des hooks clavier).
    Relâcher une touche déjà relâchée est sans effet."""
    for k in ("ctrl", "left ctrl", "right ctrl", "alt", "left alt",
              "right alt", "alt gr", "shift", "left shift", "right shift",
              "left windows", "right windows"):
        try:
            kbd.release(k)
        except Exception:
            pass


def capture_selection(kbd):
    """Copie la sélection courante via Ctrl+C simulé ; restaure le presse-papiers."""
    old_text = _clip_get_text()
    # attendre que les modificateurs du raccourci soient relâchés
    deadline = time.time() + 1.0
    while time.time() < deadline and any(
            kbd.is_pressed(k) for k in ("ctrl", "shift", "alt", "windows")):
        time.sleep(0.02)
    seq0 = user32.GetClipboardSequenceNumber()
    kbd.send("ctrl+c")
    text = None
    deadline = time.time() + 0.8
    while time.time() < deadline:
        time.sleep(0.03)
        if user32.GetClipboardSequenceNumber() != seq0:
            text = _clip_get_text()
            break
    _release_modifiers(kbd)
    if old_text is not None and text is not None and text != old_text:
        threading.Timer(0.3, _clip_set_text, args=(old_text,)).start()
    return text


# ---------------------------------------------------------------- lecteur audio
class Player:
    def __init__(self):
        import sounddevice as sd
        self._sd = sd
        self._lock = threading.Lock()
        self._stream = None
        self._sr = None

    def _ensure_stream(self, sr):
        if self._stream is None or self._sr != sr:
            if self._stream is not None:
                self._stream.close()
            self._stream = self._sd.OutputStream(
                samplerate=sr, channels=1, dtype="float32")
            self._stream.start()
            self._sr = sr

    def play_chunks(self, chunks, sr, stop_event):
        """Joue un itérateur de chunks float32; s'interrompt sur stop_event."""
        import numpy as np
        with self._lock:
            self._ensure_stream(sr)
            block = max(1, int(sr * 0.2))
            for chunk in chunks:
                buf = np.asarray(chunk, dtype="float32").reshape(-1, 1)
                for i in range(0, len(buf), block):
                    if stop_event.is_set():
                        self._stream.abort()
                        self._stream.start()
                        return
                    self._stream.write(np.ascontiguousarray(buf[i:i + block]))
            if stop_event.is_set():
                self._stream.abort()
                self._stream.start()


# ---------------------------------------------------------------- pastille écran
class Overlay:
    """Pastille toujours au premier plan : etat de l'appli en un coup d'oeil.

    Grise = chargement, bleue = pret, verte animee = lecture en cours,
    orange clignotante avec compte a rebours = extinction automatique
    imminente. Clic gauche = stop + remise a zero du minuteur.

    C'est une fenetre fille de la racine Tk cachee creee par main() : la
    racine survit a l'extinction de la pastille, ce qui permet d'ouvrir les
    reglages meme quand l'overlay est desactive."""

    COLORS = {"loading": "#8a8a8a", "idle": "#3a6eff", "speaking": "#2ea043",
              "warning": "#e8850c"}
    TRANS = "#010203"

    def __init__(self, app, root):
        import tkinter as tk
        self.app = app
        self.win = tk.Toplevel(root)
        self.win.title("Open-TTS")
        self.win.overrideredirect(True)
        self.win.attributes("-topmost", True)
        self.win.attributes("-alpha", 0.92)
        self.win.attributes("-transparentcolor", self.TRANS)
        self.win.config(bg=self.TRANS)
        self.canvas = tk.Canvas(self.win, bg=self.TRANS, highlightthickness=0)
        self.canvas.pack()
        self.canvas.bind("<Button-1>", self._on_click)
        self._phase = 0
        self._pulse = 0
        self._alpha = None
        self._closed = False
        self.reposition()
        self._tick()

    def reposition(self):
        """(Re)calcule taille et position d'apres CFG (appele apres reglages)."""
        scale = float(CFG.get("overlay_scale", 1.0))
        self.w = max(60, int(104 * scale))
        self.h = max(24, int(40 * scale))
        sw = self.win.winfo_screenwidth()
        sh = self.win.winfo_screenheight()
        pos = CFG.get("overlay_position", "bottom-right")
        margin_x, margin_y = 14, 58  # au-dessus de la barre des taches
        if pos == "bottom":
            x, y = (sw - self.w) // 2, sh - self.h - margin_y
        elif pos == "top-right":
            x, y = sw - self.w - margin_x, 12
        else:  # bottom-right
            x, y = sw - self.w - margin_x, sh - self.h - margin_y
        self.win.geometry("%dx%d+%d+%d" % (self.w, self.h, x, y))
        self.canvas.config(width=self.w, height=self.h)

    def destroy(self):
        self._closed = True
        try:
            self.win.destroy()
        except Exception:
            pass

    def _on_click(self, _event):
        # un clic = j'arrete la lecture, et je signale que je suis la
        self.app.stop()
        self.app.touch()

    def _state(self):
        if not self.app.ready.is_set():
            return "loading"
        if self.app.speaking.is_set():
            return "speaking"
        rem = self.app.auto_quit_remaining()
        try:
            warn = float(CFG.get("auto_quit_warn_minutes", 3)) * 60
        except (TypeError, ValueError):
            warn = 180.0
        if rem is not None and warn > 0 and rem <= warn:
            return "warning"
        return "idle"

    def _tick(self):
        if self._closed:
            return
        if not self.app._alive:
            self.destroy()
            return
        try:
            st = self._state()
            self._draw(st)
            # clignotement lent quand l'extinction approche
            if st == "warning":
                self._pulse = (self._pulse + 1) % 6
                alpha = 0.95 if self._pulse < 3 else 0.40
            else:
                self._pulse = 0
                alpha = 0.92
            if alpha != self._alpha:
                self.win.attributes("-alpha", alpha)
                self._alpha = alpha
        except Exception:
            log.exception("overlay")
        self.win.after(160, self._tick)

    def _draw(self, st):
        c = self.canvas
        c.delete("all")
        col = self.COLORS[st]
        w, h = self.w, self.h
        r = h // 2
        # pastille (deux demi-cercles + rectangle), avec lisere sombre pour
        # rester lisible sur un fond clair
        c.create_oval(0, 0, h, h, fill=col, outline="#0d1117")
        c.create_oval(w - h, 0, w, h, fill=col, outline="#0d1117")
        c.create_rectangle(r, 0, w - r, h, fill=col, outline="")
        c.create_line(r, 0, w - r, 0, fill="#0d1117")
        c.create_line(r, h - 1, w - r, h - 1, fill="#0d1117")

        if st == "warning":
            rem = self.app.auto_quit_remaining() or 0
            if rem >= 60:
                label = "%d min" % max(1, int(math.ceil(rem / 60.0)))
            else:
                label = "%d s" % max(1, int(rem))
            c.create_text(w // 2, h // 2 + 1, text="⏻ " + label,
                          fill="white",
                          font=("Segoe UI", max(8, int(h * 0.34)), "bold"))
            return

        if st == "speaking":
            self._phase = (self._phase + 1) % 4
            pattern = [(0.30, 0.68, 0.45), (0.60, 0.30, 0.70),
                       (0.72, 0.55, 0.32), (0.45, 0.70, 0.58)][self._phase]
        else:
            pattern = (0.32, 0.58, 0.32)
        bw = max(3, int(h * 0.11))
        gap = bw + max(3, int(h * 0.11))
        x0 = w // 2 - gap
        for i, f in enumerate(pattern):
            bh = max(4, int(h * f))
            x = x0 + i * gap - bw // 2
            c.create_rectangle(x, (h - bh) // 2, x + bw, (h + bh) // 2,
                               fill="white", outline="")


# ---------------------------------------------------------------- orchestrateur
class App:
    def __init__(self):
        self.engine = None
        self.ready = threading.Event()
        self.player = Player()
        self.requests = queue.Queue()
        self.stop_current = threading.Event()
        self.speaking = threading.Event()
        self.tray = None
        self._alive = True
        self.last_activity = time.time()
        self.tk_root = None          # racine Tk cachee (proprietaire de la boucle)
        self.overlay = None
        self._hotkey_handle = None
        self._settings_window = None

    # ---- worker TTS
    def tts_worker(self):
        while self._alive:
            text = self.requests.get()
            if text is None:
                return
            self.stop_current.clear()
            self.speaking.set()
            self._set_icon(True)
            try:
                chunks = self.engine.synthesize_stream(text, self.stop_current)
                self.player.play_chunks(chunks, self.engine.sr,
                                        self.stop_current)
            except Exception:
                log.exception("échec de synthèse")
                chime("error")
            finally:
                self.speaking.clear()
                self._set_icon(False)
                self.touch()

    # ---- actions
    def on_hotkey(self):
        threading.Thread(target=self._handle_hotkey, daemon=True).start()

    def _handle_hotkey(self):
        import keyboard as kbd
        self.touch()
        if not self.ready.is_set():
            chime("error")
            return
        if self.speaking.is_set():
            self.stop()
            return
        text = capture_selection(kbd)
        if not text or not text.strip():
            chime("error")
            return
        self.speak(text)

    def speak(self, text):
        """Nettoie puis met un texte en lecture (interrompt la lecture en cours)."""
        from textclean import clean_text
        cleaned = clean_text(text)
        if not cleaned:
            chime("error")
            return
        log.info("lecture de %d caractères", len(cleaned))
        self.stop()
        self.touch()
        self.requests.put(cleaned)

    def stop(self):
        self.stop_current.set()
        # vider la file d'attente
        try:
            while True:
                self.requests.get_nowait()
        except queue.Empty:
            pass

    # ---- minuteur d'inactivite
    def touch(self):
        """Signale une activite : remet le minuteur d'extinction a zero."""
        self.last_activity = time.time()

    def auto_quit_remaining(self):
        """Secondes avant extinction automatique, ou None si desactivee."""
        try:
            timeout = float(CFG.get("auto_quit_minutes", 0)) * 60
        except (TypeError, ValueError):
            return None
        if timeout <= 0:
            return None
        if self.speaking.is_set():
            return timeout
        return max(0.0, timeout - (time.time() - self.last_activity))

    def watchdog(self):
        """Eteint l'appli apres N minutes sans lecture (libere RAM/VRAM)."""
        if self.auto_quit_remaining() is None:
            log.info("extinction automatique desactivee")
            return
        log.info("extinction automatique apres %s min d'inactivite",
                 CFG.get("auto_quit_minutes"))
        while self._alive:
            time.sleep(2.0)
            if self.speaking.is_set():
                self.touch()
                continue
            rem = self.auto_quit_remaining()
            if rem is not None and rem <= 0:
                log.info("inactivite de %s min -> extinction automatique",
                         CFG.get("auto_quit_minutes"))
                self.quit()
                return

    def quit(self):
        log.info("extinction")
        self._alive = False
        self.stop()
        self.requests.put(None)
        try:
            _server.close()
        except OSError:
            pass
        if self.tray is not None:
            try:
                self.tray.stop()
            except Exception:
                pass
        # libération VRAM garantie par la fin du process
        threading.Timer(1.5, lambda: os._exit(0)).start()

    # ---- raccourci clavier
    def bind_hotkey(self):
        """(Re)enregistre le raccourci global ; repli sur F9 s'il est invalide."""
        import keyboard as kbd
        if self._hotkey_handle is not None:
            try:
                kbd.remove_hotkey(self._hotkey_handle)
            except (KeyError, ValueError):
                pass
            self._hotkey_handle = None
        # suppress=True n'a de sens que pour une touche seule (ex. F9) : sur une
        # combinaison, l'interception peut « coincer » Ctrl au niveau systeme.
        suppress = bool(CFG.get("hotkey_suppress", False))
        try:
            self._hotkey_handle = kbd.add_hotkey(CFG["hotkey"], self.on_hotkey,
                                                 suppress=suppress)
            log.info("raccourci %s enregistré (suppress=%s)", CFG["hotkey"],
                     suppress)
        except Exception:
            log.exception("raccourci %r invalide, repli sur f9", CFG["hotkey"])
            CFG["hotkey"] = "f9"
            self._hotkey_handle = kbd.add_hotkey("f9", self.on_hotkey,
                                                 suppress=suppress)

    # ---- reglages
    def open_settings(self):
        """Ouvre la fenetre de reglages sur le thread proprietaire de Tk."""
        if self.tk_root is None:
            return
        def _open():
            try:
                from settings_ui import open_settings
                open_settings(self, self.tk_root, CFG)
            except Exception:
                log.exception("ouverture des réglages")
        self.tk_root.after(0, _open)

    def apply_settings(self, new_cfg):
        """Enregistre config.json et applique les changements a chaud."""
        changed = {k for k in set(new_cfg) | set(CFG)
                   if new_cfg.get(k) != CFG.get(k)}
        if not changed:
            return changed
        configio.save_config(new_cfg)
        CFG.update(new_cfg)
        log.info("réglages modifiés : %s", ", ".join(sorted(changed)))

        if "hotkey" in changed or "hotkey_suppress" in changed:
            self.bind_hotkey()
        if changed & {"overlay", "overlay_position", "overlay_scale"}:
            self._apply_overlay_settings()
        if changed & ENGINE_KEYS:
            self.reload_engine()
        return changed

    def _apply_overlay_settings(self):
        wanted = bool(CFG.get("overlay", True))
        if not wanted:
            if self.overlay is not None:
                self.overlay.destroy()
                self.overlay = None
        elif self.overlay is None:
            self.overlay = Overlay(self, self.tk_root)
        else:
            self.overlay.reposition()

    def reload_engine(self):
        """Recharge le moteur apres un changement de moteur ou de voix."""
        self.stop()
        self.ready.clear()
        self.engine = None
        self._set_icon(False)
        if self.tray is not None:
            self.tray.title = "Open-TTS — chargement…"
        try:  # rendre la VRAM du moteur precedent sans attendre le GC
            import torch
            torch.cuda.empty_cache()
        except Exception:
            pass
        threading.Thread(target=self.load_engine_bg, daemon=True).start()

    # ---- icône tray
    def _make_icon(self, active):
        from PIL import Image, ImageDraw
        img = Image.new("RGBA", (64, 64), (0, 0, 0, 0))
        d = ImageDraw.Draw(img)
        bg = (46, 160, 67, 255) if active else (58, 110, 255, 255)
        if not self.ready.is_set():
            bg = (120, 120, 120, 255)
        d.rounded_rectangle([2, 2, 62, 62], radius=14, fill=bg)
        # haut-parleur
        d.polygon([(14, 26), (24, 26), (34, 16), (34, 48), (24, 38), (14, 38)],
                  fill=(255, 255, 255, 255))
        d.arc([36, 22, 50, 42], start=-55, end=55, fill=(255, 255, 255, 255),
              width=3)
        d.arc([40, 16, 60, 48], start=-50, end=50, fill=(255, 255, 255, 230),
              width=3)
        return img

    def _set_icon(self, active):
        if self.tray is not None:
            try:
                self.tray.icon = self._make_icon(active)
            except Exception:
                pass

    def build_tray(self):
        import pystray
        menu = pystray.Menu(
            pystray.MenuItem("Lire la sélection  (raccourci : {})".format(
                CFG["hotkey"].upper()), lambda icon, item: self.on_hotkey()),
            pystray.MenuItem("Stop", lambda icon, item: self.stop()),
            pystray.MenuItem("Réglages…", lambda icon, item: self.open_settings()),
            pystray.MenuItem("Quitter (libère la VRAM)",
                             lambda icon, item: self.quit()),
        )
        self.tray = pystray.Icon("open-tts", self._make_icon(False),
                                 "Open-TTS — chargement…", menu)
        return self.tray

    # ---- serveur de contrôle (toggle/stop externes)
    def run_server(self):
        while self._alive:
            try:
                conn, _ = _server.accept()
            except OSError:
                return
            with conn:
                try:
                    cmd = conn.recv(64).decode("utf-8", "ignore").strip()
                except OSError:
                    continue
            if cmd == "quit":
                self.quit()
            elif cmd == "stop":
                self.stop()
            elif cmd == "settings":
                self.open_settings()

    # ---- chargement du moteur
    def load_engine_bg(self):
        try:
            t0 = time.time()
            from engines import load_engine
            self.engine = load_engine(CFG)
            self.ready.set()
            log.info("moteur %s prêt en %.1fs", CFG["engine"], time.time() - t0)
            if self.tray is not None:
                self.tray.title = "Open-TTS — prêt ({}, raccourci {})".format(
                    CFG["engine"], CFG["hotkey"].upper())
            self._set_icon(False)
            chime("ready")
        except Exception:
            log.exception("échec du chargement du moteur")
            chime("error")
            if self.tray is not None:
                self.tray.title = "Open-TTS — ERREUR (voir open_tts.log)"


def main():
    import tkinter as tk

    app = App()
    threading.Thread(target=app.run_server, daemon=True).start()
    threading.Thread(target=app.tts_worker, daemon=True).start()
    threading.Thread(target=app.load_engine_bg, daemon=True).start()
    threading.Thread(target=app.watchdog, daemon=True).start()

    app.bind_hotkey()
    app.build_tray().run_detached()

    # Racine Tk cachee : elle porte la boucle d'evenements, ce qui permet
    # d'ouvrir les reglages meme quand la pastille est desactivee.
    root = tk.Tk()
    root.withdraw()
    app.tk_root = root
    if CFG.get("overlay", True):
        app.overlay = Overlay(app, root)

    def _watch_alive():
        if not app._alive:
            root.quit()
            return
        root.after(300, _watch_alive)

    root.after(300, _watch_alive)
    root.mainloop()  # bloque jusqu'à quit()
    os._exit(0)


if __name__ == "__main__":
    main()
