# DBD Clock Overlay

A free, open-source Windows overlay for **Dead by Daylight**. It works like the Xbox Game Bar: transparent panels you can show, hide and move, with one key to turn them all on or off.

> Fan-made and not affiliated with, endorsed by or sponsored by Behaviour Interactive.

| Panel | What it does | Default |
|---|---|---|
| **Map Clock** | Clock-callout face for the map you're on, top right like a GTA/COD minimap. Detects the map from the loading screen. | **On** |
| **Teammate Perks** | Press TAB once in a match: it reads the player list and shows each player's perks next to their name, for the rest of the match. | **On** |
| Chaos Shuffle | Shows your own random perks with names and short summaries. | Off |
| HUD Assist | Bold outlines and labels on survivor portraits: **HOOKED**, **DOWN**, **CAGED**. | Off |
| Sound Captions | Subtitles for game sounds, e.g. `[GUN COCKS] ▶`, with left/right direction. For deaf and hard-of-hearing players. | Off |
| Flash Dimmer | Softens sudden white-out flashes (light sensitivity). | Off |

Turn panels on or off with `"enabled"` in `config.json`.

## How it works, and what it never does

- It draws one **transparent, click-through window** over your screen.
- It **reads screen pixels** (and, for captions, the **sound your speakers play**). It recognises text with Windows' built-in OCR and compares images with ones saved on your own PC.
- It **never** reads or writes game memory, injects anything, hooks DirectX, sends keypresses, or changes game files. It only listens for the TAB key to know when to read the player list.
- It only shows information that's already on your screen or coming out of your speakers.

**Use at your own risk.** This tool isn't approved or whitelisted by Behaviour. Their rules forbid third-party tools that give an unfair advantage unless they're whitelisted, so no one can promise you won't be banned.

## Install

1. Download `DBDClockOverlay.exe` from [Releases](../../releases).
2. Set DBD to **Borderless** or **Windowed**. Overlays can't draw over exclusive fullscreen.
3. Run it. It creates `config.json`, `perk_library/`, `hud_templates/`, `sound_captions/` and `captures/` next to the exe.

Requires Windows 10 or 11 with an OCR language installed. English is installed by default on English Windows.

## Hotkeys

| Key | Action |
|---|---|
| F8 | Show / hide **all** panels |
| Alt+1 … Alt+6 | Show / hide one panel (Clock, Team Perks, Chaos Shuffle, HUD Assist, Captions, Flash Dimmer) |
| Ctrl+F7 | **Edit mode**: drag panels where you want them, then press Ctrl+F7 again to save |
| F7 | Save a calibration screenshot (see [CALIBRATION](docs/CALIBRATION.md)) |
| Alt+P | Perk detail: 1 = icons, 2 = icons + names, 3 = icons + names + summaries |
| Alt+C | Clear perks read this match |
| F9 / F10 | Next / previous map (manual) |
| Ctrl+F8 | Pause / resume map auto-detect |
| Ctrl+Shift+F8 | Quit |

## Set-up guides

- [Perk library](docs/PERK_LIBRARY.md): how perks get named. This is a one-time job, and the app collects the icons for you.
- [Calibration](docs/CALIBRATION.md): match the read areas to your resolution and HUD scale.
- [Sound captions](docs/CAPTIONS.md): add sounds to caption.
- [Accessibility roadmap](docs/ACCESSIBILITY.md)

## No game files in this repo

The repo contains **no game artwork, sounds or perk text**. Perk icons, HUD examples and sound clips all come from **your own screen and speakers** and stay on your PC. Perk summaries are written by contributors in their own words.

## Run from source

```bat
python -m pip install -r requirements.txt
set PYTHONPATH=src
python -m dbd_clock_overlay
python -m dbd_clock_overlay --demo "Coal Tower"
python -m dbd_clock_overlay --selftest
```

Pushing a `v*` tag builds `DBDClockOverlay.exe` and attaches it to the release.

## Support the project

The overlay is **free and always will be**. Every feature is free for everyone, and donating doesn't unlock anything.
If it helps you and you'd like to say thanks, you can [buy me a coffee on Ko-fi](https://ko-fi.com/e30ame) ☕

## License

MIT
