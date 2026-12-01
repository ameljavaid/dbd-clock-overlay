# Sound captions

Captions trigger when a sound playing on your PC matches a short clip you've saved.

1. Record the sound from your own game: a 0.3–1.5 second clip, with as little other noise as possible. Any recorder that captures desktop audio works (e.g. Audacity with WASAPI loopback, or OBS).
2. Save it as a 16-bit WAV named after the caption, e.g. `sound_captions/Gun cocks.wav`.
3. Set `"captions": {"enabled": true}` in `config.json` and restart.

The overlay shows `[GUN COCKS]` with ◀ or ▶ when the sound comes mostly from one side. If it fires too often, raise `threshold` (default 0.72). If it misses sounds, lower it.

It can only caption sounds your PC actually plays. If a perk silences a sound in game, there's no caption for it either, so hearing and deaf players get the same information.

Clips are game audio, so please **don't** commit them to the repo.
