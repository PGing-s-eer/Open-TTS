# voices/

Drop your own voice recordings here to use the **pocket** engine (local voice
cloning, CPU-only).

Everything in this folder except this file is **git-ignored on purpose**: a
voice recording is personal data, and it must never end up in a public repo.

## Adding a voice

1. Record 30–45 seconds of continuous speech: normal pace, no background
   music, no other speaker. A phone memo or Windows Voice Recorder is fine.
2. Run:

   ```powershell
   .\app\.venv\Scripts\python.exe scripts\add_voice.py C:\path\to\recording.m4a --name alex
   ```

   The script converts to mono 24 kHz, trims leading/trailing silence,
   normalises the level and writes `voices/alex.wav`.
3. Point the app at it — either from **Settings…** in the tray menu, or in
   `app/config.json`:

   ```json
   { "engine": "pocket", "pocket_voice": "alex.wav" }
   ```

Add `--preview` to the command to hear a generated sample right away, and
`--list` to see the voices already present.

There is no training step: Pocket TTS reads the recording and infers the
timbre on the fly, so a new voice is usable within seconds.

## Requirements

The pocket weights are gated: accept the terms at
<https://huggingface.co/kyutai/pocket-tts>, then log in once with
`hf auth login` (from `app/.venv/Scripts/`). Without that, the pocket engine fails to start
(the tray icon turns to an error state) while the other two engines keep
working.

## Consent

Only clone a voice you have the right to clone — your own, or one whose owner
has explicitly agreed. Cloning someone's voice without consent is, depending
on where you live, both illegal and a good way to hurt people.
