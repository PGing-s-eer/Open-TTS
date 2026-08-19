# -*- coding: utf-8 -*-
"""Fenêtre de réglages (Tkinter) ouverte depuis l'icône de la zone de notification.

Interface en anglais, comme le reste de ce qui est visible publiquement.

Tout est appliqué à chaud : changer de moteur ou de voix recharge le modèle en
arrière-plan, changer le raccourci le ré-enregistre. Aucun redémarrage, et la
fenêtre reste ouverte apres un enregistrement pour permettre d'essayer
plusieurs voix a la suite.

La fenêtre doit être créée sur le thread qui possède la boucle Tk : les appels
venus du tray passent par root.after(0, ...) — voir open_settings().
"""
import os
import tkinter as tk
from tkinter import messagebox, ttk

import configio
from engines import list_voice_files

ENGINES = [
    ("kyutai", "Kyutai 1.6B — bilingual FR/EN, GPU (~4.2 GB VRAM)"),
    ("kokoro", "Kokoro 82M — lightweight, GPU (~1.3 GB VRAM)"),
    ("pocket", "Pocket — cloned voice, CPU only (no VRAM)"),
]

KYUTAI_VOICES = [
    ("unmute-prod-website/developpeuse-3.wav", "Developpeuse 3 — female, FR"),
    ("unmute-prod-website/fabieng-enhanced-v2.wav", "Fabien G — male, FR"),
    ("unmute-prod-website/degaulle-2.wav", "De Gaulle — male, FR"),
    ("expresso/ex03-ex01_happy_001_channel1_334s.wav", "Expresso happy — EN"),
]
KOKORO_FR = ["ff_siwis"]
KOKORO_EN = ["af_heart", "af_bella", "af_nicole", "am_michael", "am_puck",
             "bf_emma", "bm_george"]
POSITIONS = ["bottom-right", "bottom", "top-right"]

TEST_SENTENCE = ("This is a preview of the selected voice. "
                 "Le endpoint /api/users renvoie un timeout.")

FIELD_WIDTH = 44
HINT_COLOR = "#6b6b6b"


class SettingsWindow(tk.Toplevel):
    def __init__(self, master, app, cfg):
        super().__init__(master)
        self.app = app
        self.cfg = cfg
        self._preview_job = None
        self.title("Open-TTS — Settings")
        self.resizable(False, False)
        try:
            self.iconbitmap(os.path.join(configio.APP_DIR, "open_tts.ico"))
        except Exception:
            pass

        self.vars = {
            "engine": tk.StringVar(value=cfg.get("engine", "kyutai")),
            "kokoro_voice_fr": tk.StringVar(value=cfg.get("kokoro_voice_fr", "")),
            "kokoro_voice_en": tk.StringVar(value=cfg.get("kokoro_voice_en", "")),
            "pocket_voice": tk.StringVar(value=cfg.get("pocket_voice", "")),
            "speed": tk.DoubleVar(value=float(cfg.get("speed", 1.0))),
            "hotkey": tk.StringVar(value=cfg.get("hotkey", "ctrl+alt+j")),
            "overlay": tk.BooleanVar(value=bool(cfg.get("overlay", True))),
            "overlay_position": tk.StringVar(
                value=cfg.get("overlay_position", "bottom-right")),
            "overlay_scale": tk.DoubleVar(value=float(cfg.get("overlay_scale", 1.0))),
            "sounds": tk.BooleanVar(value=bool(cfg.get("sounds", True))),
            "auto_quit_minutes": tk.IntVar(
                value=int(cfg.get("auto_quit_minutes", 15))),
        }
        self.status = tk.StringVar(value="")

        outer = ttk.Frame(self, padding=16)
        outer.grid(sticky="nsew")
        outer.columnconfigure(0, weight=1)
        self._build_engine(outer, 0)
        self._build_voice(outer, 1)
        self._build_behaviour(outer, 2)
        self._build_footer(outer, 3)
        self._sync_voice_panel()

        self.protocol("WM_DELETE_WINDOW", self._on_close)
        self.bind("<Escape>", lambda _e: self._on_close())
        self.update_idletasks()
        self._center_on_screen()

    # -------------------------------------------------------------- sections
    def _build_engine(self, parent, row):
        box = ttk.LabelFrame(parent, text="Engine", padding=(12, 8, 12, 10))
        box.grid(row=row, column=0, sticky="ew", pady=(0, 12))
        for i, (name, label) in enumerate(ENGINES):
            ttk.Radiobutton(box, text=label, value=name,
                            variable=self.vars["engine"],
                            command=self._sync_voice_panel).grid(
                row=i, column=0, sticky="w", pady=2)

    def _build_voice(self, parent, row):
        box = ttk.LabelFrame(parent, text="Voice", padding=(12, 8, 12, 10))
        box.grid(row=row, column=0, sticky="ew", pady=(0, 12))
        box.columnconfigure(1, weight=1)
        grid = _RowStacker(box)

        self._kyutai_combo = ttk.Combobox(
            box, values=[v[1] for v in KYUTAI_VOICES], width=FIELD_WIDTH)
        self._set_combo_from_value(self._kyutai_combo, KYUTAI_VOICES,
                                   self.cfg.get("kyutai_voice", ""))
        self._kyutai_rows = [grid.field(
            "Kyutai voice", self._kyutai_combo,
            "free text accepted: any path from the kyutai/tts-voices repo")]

        grid.reset()
        self._kokoro_rows = [
            grid.field("French voice",
                       ttk.Combobox(box, values=KOKORO_FR, width=FIELD_WIDTH,
                                    textvariable=self.vars["kokoro_voice_fr"])),
            grid.field("English voice",
                       ttk.Combobox(box, values=KOKORO_EN, width=FIELD_WIDTH,
                                    textvariable=self.vars["kokoro_voice_en"]),
                       "the language of the text is detected automatically"),
        ]

        grid.reset()
        voices = list_voice_files()
        hint = ("recordings found in voices/" if voices else
                "voices/ is empty — add one with scripts/add_voice.py")
        self._pocket_rows = [grid.field(
            "Recording",
            ttk.Combobox(box, values=voices, width=FIELD_WIDTH,
                         textvariable=self.vars["pocket_voice"]), hint)]

        # ligne partagee, sous les panneaux propres a chaque moteur
        grid.reset(start=6)
        self._speed_value = ttk.Label(box, text="")
        self._speed_rows = [grid.field(
            "Speed",
            ttk.Scale(box, from_=0.6, to=1.6, orient="horizontal",
                      variable=self.vars["speed"], command=self._on_speed))]
        self._speed_value.grid(row=6, column=2, padx=(8, 0))
        self._on_speed(None)

        self._preview_btn = ttk.Button(box, text="Preview voice",
                                       command=self._on_preview)
        self._preview_btn.grid(row=10, column=1, sticky="w", pady=(10, 0))

    def _build_behaviour(self, parent, row):
        box = ttk.LabelFrame(parent, text="Behaviour", padding=(12, 8, 12, 10))
        box.grid(row=row, column=0, sticky="ew", pady=(0, 12))
        box.columnconfigure(1, weight=1)
        grid = _RowStacker(box)

        grid.field("Hotkey",
                   ttk.Entry(box, textvariable=self.vars["hotkey"],
                             width=FIELD_WIDTH + 2),
                   "examples: ctrl+alt+j, f9, ctrl+shift+l")
        grid.checkbox("Show status pill", self.vars["overlay"])
        grid.field("Pill position",
                   ttk.Combobox(box, values=POSITIONS, width=FIELD_WIDTH,
                                state="readonly",
                                textvariable=self.vars["overlay_position"]))
        grid.field("Pill size",
                   ttk.Spinbox(box, from_=0.6, to=3.0, increment=0.1,
                               width=FIELD_WIDTH,
                               textvariable=self.vars["overlay_scale"]),
                   "1.0 is the default size")
        grid.field("Auto-quit",
                   ttk.Spinbox(box, from_=0, to=240, increment=5,
                               width=FIELD_WIDTH,
                               textvariable=self.vars["auto_quit_minutes"]),
                   "minutes without a read before shutting down — 0 disables it")
        grid.checkbox("Confirmation sounds", self.vars["sounds"])

    def _build_footer(self, parent, row):
        bar = ttk.Frame(parent)
        bar.grid(row=row, column=0, sticky="ew")
        bar.columnconfigure(0, weight=1)
        ttk.Label(bar, textvariable=self.status, foreground=HINT_COLOR).grid(
            row=0, column=0, sticky="w")
        ttk.Button(bar, text="Close", command=self._on_close).grid(
            row=0, column=1, padx=(12, 8))
        ttk.Button(bar, text="Save", command=self._on_save).grid(row=0, column=2)

    # --------------------------------------------------------------- helpers
    @staticmethod
    def _set_combo_from_value(combo, pairs, value):
        for val, label in pairs:
            if val == value:
                combo.set(label)
                return
        combo.set(value)

    @staticmethod
    def _value_from_combo(combo, pairs):
        text = combo.get().strip()
        for val, label in pairs:
            if text == label:
                return val
        return text  # saisie libre : chemin de voix arbitraire

    def _grid_rows(self, rows, visible):
        for widgets in rows:
            for w in widgets:
                if visible:
                    w.grid()
                else:
                    w.grid_remove()

    def _sync_voice_panel(self):
        engine = self.vars["engine"].get()
        self._grid_rows(self._kyutai_rows, engine == "kyutai")
        self._grid_rows(self._kokoro_rows, engine == "kokoro")
        self._grid_rows(self._pocket_rows, engine == "pocket")
        self._grid_rows(self._speed_rows, engine == "kokoro")
        if engine == "kokoro":
            self._speed_value.grid()
        else:
            self._speed_value.grid_remove()

    def _on_speed(self, _event):
        self._speed_value.config(text="%.2f" % self.vars["speed"].get())

    def _center_on_screen(self):
        w, h = self.winfo_width(), self.winfo_height()
        x = (self.winfo_screenwidth() - w) // 2
        y = max(0, (self.winfo_screenheight() - h) // 3)
        self.geometry("+%d+%d" % (x, y))

    def _set_status(self, text, clear_after=None):
        self.status.set(text)
        if clear_after:
            self.after(clear_after, lambda: self.status.get() == text
                       and self.status.set(""))

    # --------------------------------------------------------------- actions
    def _collect(self):
        cfg = dict(self.cfg)
        cfg["engine"] = self.vars["engine"].get()
        cfg["kyutai_voice"] = self._value_from_combo(self._kyutai_combo,
                                                     KYUTAI_VOICES)
        for key in ("kokoro_voice_fr", "kokoro_voice_en", "pocket_voice",
                    "hotkey", "overlay_position"):
            cfg[key] = self.vars[key].get().strip()
        cfg["speed"] = round(float(self.vars["speed"].get()), 2)
        cfg["overlay"] = bool(self.vars["overlay"].get())
        cfg["overlay_scale"] = round(float(self.vars["overlay_scale"].get()), 2)
        cfg["sounds"] = bool(self.vars["sounds"].get())
        cfg["auto_quit_minutes"] = int(self.vars["auto_quit_minutes"].get())
        return cfg

    def _apply(self):
        """Valide et applique les reglages. Retourne les cles modifiees, ou None."""
        try:
            new_cfg = self._collect()
        except (tk.TclError, ValueError):
            messagebox.showerror("Open-TTS", "A numeric value is invalid.",
                                 parent=self)
            return None
        if not new_cfg["hotkey"]:
            messagebox.showerror("Open-TTS", "The hotkey cannot be empty.",
                                 parent=self)
            return None
        try:
            return self.app.apply_settings(new_cfg)
        except Exception as exc:
            messagebox.showerror("Open-TTS",
                                 "Settings were not applied:\n%s" % exc,
                                 parent=self)
            return None

    def _on_save(self):
        """Enregistre sans fermer : on peut enchainer les essais de voix."""
        changed = self._apply()
        if changed is None:
            return
        if not changed:
            self._set_status("Nothing to save.", clear_after=3000)
        elif not self.app.ready.is_set():
            self._set_status("Saved — reloading the model…")
        else:
            self._set_status("Saved.", clear_after=4000)

    def _on_preview(self):
        """Applique les changements en attente, puis lit une phrase de test."""
        if self._apply() is None:
            return
        self._wait_and_speak()

    def _wait_and_speak(self, attempts=0):
        if self._preview_job is not None:
            self.after_cancel(self._preview_job)
            self._preview_job = None
        if self.app.ready.is_set():
            self._set_status("Playing a preview…", clear_after=6000)
            self.app.speak(TEST_SENTENCE)
            return
        if attempts > 900:  # ~6 min : le chargement a echoue, voir le journal
            self._set_status("The model failed to load — see app/open_tts.log")
            return
        self._set_status("Loading the model…")
        self._preview_job = self.after(
            400, lambda: self._wait_and_speak(attempts + 1))

    def _on_close(self):
        if self._preview_job is not None:
            self.after_cancel(self._preview_job)
            self._preview_job = None
        self.destroy()


class _RowStacker:
    """Empile libelle + champ + note d'aide, chacun sur sa propre ligne.

    Les notes d'aide etaient auparavant posees sur la meme ligne que le champ,
    ce qui les faisait chevaucher la zone de saisie."""

    def __init__(self, parent, start=0):
        self.parent = parent
        self.row = start

    def reset(self, start=0):
        self.row = start

    def field(self, label, widget, hint=None):
        lab = ttk.Label(self.parent, text=label)
        lab.grid(row=self.row, column=0, sticky="w", padx=(0, 12), pady=(4, 0))
        widget.grid(row=self.row, column=1, sticky="ew", pady=(4, 0))
        widgets = [lab, widget]
        self.row += 1
        if hint:
            note = ttk.Label(self.parent, text=hint, foreground=HINT_COLOR,
                             font=("Segoe UI", 8))
            note.grid(row=self.row, column=1, sticky="w", pady=(1, 4))
            widgets.append(note)
            self.row += 1
        return widgets

    def checkbox(self, label, variable):
        box = ttk.Checkbutton(self.parent, text=label, variable=variable)
        box.grid(row=self.row, column=1, sticky="w", pady=(8, 2))
        self.row += 1
        return [box]


def open_settings(app, root, cfg):
    """Ouvre (ou ramène au premier plan) la fenêtre de réglages."""
    existing = getattr(app, "_settings_window", None)
    if existing is not None and existing.winfo_exists():
        existing.deiconify()
        existing.lift()
        existing.focus_force()
        return existing
    window = SettingsWindow(root, app, cfg)
    app._settings_window = window
    window.lift()
    window.focus_force()
    return window
