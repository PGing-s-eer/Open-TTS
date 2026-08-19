# Open-TTS

**Select text anywhere in Windows, press a hotkey, hear it read aloud — by a
model running entirely on your own machine.**

No account, no API key, no telemetry, no network. Open-TTS lives in the system
tray, waits for a keystroke, grabs whatever text you have selected in any
application, and speaks it. Press again to stop.

It was built for reading long terminal and chat output — the text cleaner
strips markdown, skips code blocks, and spells out `config.yaml` as
"config point yaml" instead of stumbling over it.

---

## Highlights

- **100 % local.** Verified offline: `tests/check_offline.py` blocks every
  non-loopback socket and still synthesises.
- **Three engines, one config line.** Bilingual FR/EN (Kyutai), lightweight
  (Kokoro), or your own cloned voice (Pocket, CPU-only).
- **Voice cloning in seconds.** Drop a 30-second recording in `voices/`, run
  one script, done — no training, no cloud.
- **Settings GUI.** Change engine, voice, hotkey or overlay from the tray;
  the model reloads in the background, no restart.
- **One button on/off.** Launching the shortcut while it runs shuts it down —
  perfect for a Stream Deck key.
- **Frees the VRAM when idle.** Auto-quits after 15 minutes without a read,
  with a visible countdown first.

## Requirements

| | |
|---|---|
| OS | Windows 10 / 11 (tray, clipboard and hotkey are Win32-specific) |
| Python | 3.11 recommended (3.10–3.12 should work) |
| GPU | NVIDIA with ~5 GB free VRAM for the default engine. CPU-only works too — use the `pocket` engine, or install the CPU build of PyTorch |
| Disk | ~3 GB of models downloaded to your Hugging Face cache on first run |

## Install

```powershell
git clone https://github.com/PGing-s-eer/Open-TTS.git
cd Open-TTS
powershell -ExecutionPolicy Bypass -File scripts\install.ps1
powershell -ExecutionPolicy Bypass -File scripts\create_shortcut.ps1
```

`install.ps1` creates `app\.venv`, installs PyTorch from the CUDA index
(`-Cuda cu128` by default, or `-Cuda cpu`), installs the rest, and seeds
`app\config.json`. `create_shortcut.ps1` puts an **Open-TTS** shortcut on your
desktop.

Then double-click the shortcut. A chime plays when the model is loaded
(10–20 s on first start, less afterwards).

## Use

1. Select text with the mouse, in any application.
2. Press **Ctrl+Alt+J**.
3. Speech starts in 1–2 seconds. Press again — or click the pill — to stop.

An error beep means either nothing was selected, or the model is still loading.

### The status pill

A small pill sits above the clock, bottom-right, whenever the app is running.
**Pill visible = app on. No pill = app off.**

| Colour | Meaning |
|---|---|
| Grey | model still loading |
| Blue | ready |
| Green, animated bars | speaking — click to stop |
| Orange, blinking, with a countdown | about to auto-quit; click to cancel |

Move it, resize it or hide it from **Settings…**, or with
`overlay_position` / `overlay_scale` / `overlay` in the config.

### Tray menu

Right-click the tray icon for **Read selection**, **Stop**, **Settings…** and
**Quit (frees VRAM)**. Windows 11 hides new tray icons under the `^` chevron —
drag it onto the taskbar to keep it visible.

### Auto-quit

After 15 minutes with no read, the app shuts itself down and gives the VRAM
back. Three minutes before that, the pill turns orange and counts down; a
click, or any read, resets it. Set `auto_quit_minutes` to `0` to disable.

### Stream Deck

Add a **System → Open** action pointing at the `Open-TTS.lnk` shortcut. One
press starts it, the next one shuts it down.

## Settings

Right-click the tray icon → **Settings…**. Changes apply immediately: a new
hotkey is re-registered live, and a new engine or voice reloads the model in
the background. **Save** keeps the window open, and **Preview voice** applies
whatever you have changed before playing a sample — so you can audition
several voices in a row without closing anything.

Everything is stored in `app/config.json` (git-ignored — start from
`app/config.example.json`):

| Key | Default | What it does |
|---|---|---|
| `engine` | `kyutai` | `kyutai`, `kokoro` or `pocket` |
| `hotkey` | `ctrl+alt+j` | any [keyboard](https://github.com/boppreh/keyboard) combination, e.g. `f9`, `ctrl+shift+l` |
| `hotkey_suppress` | `false` | swallow the keypress. Only set it to `true` for a *single* key — on a combination it can leave Ctrl stuck down (a known keyboard-hook issue) |
| `kyutai_voice` | `unmute-prod-website/developpeuse-3.wav` | any path from the [kyutai/tts-voices](https://huggingface.co/kyutai/tts-voices) repo |
| `kyutai_cfg` / `kyutai_temp` | `2.0` / `0.6` | guidance and sampling temperature |
| `kokoro_voice_fr` / `kokoro_voice_en` | `ff_siwis` / `af_heart` | Kokoro picks one automatically from the detected language |
| `pocket_voice` | `my_voice.wav` | file in `voices/` — see below |
| `pocket_language` | `french_24l` | Pocket TTS language variant |
| `speed` | `1.0` | Kokoro only |
| `overlay` / `overlay_position` / `overlay_scale` | `true` / `bottom-right` / `1.0` | the status pill (`bottom-right`, `bottom`, `top-right`) |
| `sounds` | `true` | confirmation chimes |
| `auto_quit_minutes` / `auto_quit_warn_minutes` | `15` / `3` | idle shutdown and its warning |
| `port` | `48952` | loopback port used for the on/off toggle |

## Engines

| Engine | Languages | VRAM | Notes |
|---|---|---|---|
| **kyutai** (default) | FR + EN natively | ~4.2 GB | best for French text sprinkled with English technical terms |
| **kokoro** | FR or EN, auto-detected | ~1.3 GB | very fast and light, but pronounces English words with a French accent |
| **pocket** | FR | 0 (CPU) | your own cloned voice, leaves the GPU completely free |

The choice is backed by measurements — see [`bakeoff/README.md`](bakeoff/README.md).

## Clone your own voice

The `pocket` engine reads with a voice cloned from a short recording. There is
no training step: the model infers the timbre from the audio at load time.

1. Accept the terms at
   [huggingface.co/kyutai/pocket-tts](https://huggingface.co/kyutai/pocket-tts),
   then log in once:

   ```powershell
   app\.venv\Scripts\hf auth login
   ```

2. Record **30–45 seconds** of continuous speech — normal pace, quiet room, no
   music, one speaker.

3. Prepare it (converts to mono 24 kHz, trims silence, normalises the level):

   ```powershell
   app\.venv\Scripts\python scripts\add_voice.py C:\path\to\recording.m4a --name alex --preview
   ```

   `--preview` also synthesises a sample so you can hear the clone right away.

4. Select it in **Settings…**, or in `app/config.json`:

   ```json
   { "engine": "pocket", "pocket_voice": "alex.wav" }
   ```

`voices/` is git-ignored on purpose: voice recordings are personal data and
must never be committed. More detail in [`voices/README.md`](voices/README.md).

**Only clone a voice you own or have explicit permission to clone.**

## Privacy

Nothing leaves the machine — and you do not have to take that on faith:

```powershell
app\.venv\Scripts\python tests\check_offline.py
```

It forces `HF_HUB_OFFLINE`, monkey-patches `socket.connect` so any
non-loopback connection raises and gets logged, then runs a full synthesis. If
it succeeds with an empty `network_violations` list, no data went out. Model
downloads on the very first run are the only network access, and they come
from Hugging Face.

## Troubleshooting

| Symptom | Fix |
|---|---|
| No sound | check the Windows default output device |
| Icon stays grey | the model is still loading, or it failed — read `app/open_tts.log` (rewritten at every start) |
| Error beep on the hotkey | nothing was selected, or the model is not ready yet |
| Ctrl feels stuck | set `hotkey_suppress` back to `false` |
| Pocket engine fails to start | accept the Hugging Face terms and log in (see above); the other two engines still work |
| First read is slow | warm-up; subsequent ones are faster |

## Project layout

```
app/                 the application
  open_tts.pyw       tray app, hotkey, clipboard capture, status pill
  engines.py         Kyutai / Kokoro / Pocket behind one streaming interface
  textclean.py       markdown, code, URL and file-name cleanup before reading
  settings_ui.py     Tkinter settings window (hot-applied)
  configio.py        config load/save
scripts/             install.ps1, create_shortcut.ps1, add_voice.py
tests/               fast unit tests + the offline-proof script
voices/              your voice recordings (git-ignored)
bakeoff/             the engine comparison that picked the default
```

## Development

```powershell
app\.venv\Scripts\pip install -r requirements-dev.txt
app\.venv\Scripts\python -m pytest tests -q
```

The unit tests cover the text cleaner and need no model, no GPU and no
network — they run in well under a second.

## Uninstall

1. Delete the repository folder and the `Open-TTS.lnk` shortcut.
2. Delete the downloaded models from `%USERPROFILE%\.cache\huggingface\hub`
   (folders `models--kyutai--*`, `models--hexgrad--*`).

## Licence

Code is MIT — see [LICENSE](LICENSE). The models are not: each carries its own
terms, which you accept when you download them.

- [Kyutai TTS 1.6B](https://huggingface.co/kyutai/tts-1.6b-en_fr) — CC-BY 4.0
- [Kokoro-82M](https://huggingface.co/hexgrad/Kokoro-82M) — Apache 2.0
- [Pocket TTS](https://huggingface.co/kyutai/pocket-tts) — gated, accept the
  terms on the model page

Built on [moshi](https://github.com/kyutai-labs/moshi),
[Kokoro](https://github.com/hexgrad/kokoro),
[pystray](https://github.com/moses-palmer/pystray) and
[keyboard](https://github.com/boppreh/keyboard).
