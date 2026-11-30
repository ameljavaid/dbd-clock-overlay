# DBD Clock Overlay

A small, free, open-source Windows overlay for **Dead by Daylight** that shows a clock-callout face for the map you're on. It works out which map you're on by reading the map name from your screen, so you can call "gen at 3, killer heading to 9" with your team using the same reference.

> Fan-made and not affiliated with, endorsed by or sponsored by Behaviour Interactive.

## How it works and why it doesn't touch the game

- It draws a **separate transparent window** on top of your screen. Clicks pass straight through it.
- Every couple of seconds it **takes a screenshot** and reads the text with **Windows' built-in OCR**. When it sees a known map name (on the loading screen or in the pause/TAB menu), it switches the clock to that map.
- It **does not** read or write game memory, inject a DLL, hook DirectX, or modify any game files. As far as the game is concerned, it's the same kind of thing as a Discord or OBS window.

**Use at your own risk.** No third-party tool can promise anything about anti-cheat or Behaviour's terms of service. This tool is designed to stay entirely outside the game process.

## Install

1. Download `DBDClockOverlay.exe` from the [Releases](../../releases) page.
2. Set DBD to **Borderless/Windowed** mode. Overlays can't draw over exclusive fullscreen.
3. Run the exe. A `config.json` appears next to it the first time.

Requirements: Windows 10 or 11 with an OCR language installed. English is installed by default if Windows is in English. If you see "OCR unavailable", add a language pack under *Settings → Time & language → Language & region*.

## Hotkeys

| Key | Action |
|---|---|
| F8 | Show / hide the overlay |
| F9 / F10 | Next / previous map (manual override) |
| Ctrl+F8 | Pause / resume auto-detect |
| Ctrl+Shift+F8 | Quit |

You can change them in `config.json`.

## Settings (`config.json`)

| Key | What it does |
|---|---|
| `x`, `y`, `size`, `opacity` | Position, size and transparency of the clock |
| `ring_colour`, `accent_colour`, `text_colour` | Colours (hex) |
| `scan_interval_seconds` | How often to read the screen (default 2) |
| `monitor` | Which monitor to read (1 = primary) |
| `scan_region` | Optional: only read part of the screen, as fractions, e.g. `{"left":0,"top":0.6,"width":0.5,"height":0.4}`. Faster and fewer false matches. |
| `confirm_scans` | How many scans in a row must agree before switching (default 2) |

## Callouts

Each map can have short labels at clock positions, e.g. `"12": "Main"`, `"6": "Shack"`. To add your own **without editing the app**, create `callouts.json` next to the exe:

```json
{
  "maps": [
    { "name": "Coal Tower", "callouts": { "12": "Main", "6": "Shack" } }
  ]
}
```

Your file is merged on top of the built-in list. You can also add `"aliases"` if OCR keeps misreading a name.

The built-in map list ships **without callouts filled in yet**. Please contribute your team's or the community's standard callouts. See [CONTRIBUTING.md](CONTRIBUTING.md).

## Run from source

```bat
python -m pip install -r requirements.txt
set PYTHONPATH=src
python -m dbd_clock_overlay
python -m dbd_clock_overlay --demo "Coal Tower"   & rem preview without scanning
```

Build the exe with `build.bat`, or push a `v*` tag and GitHub Actions attaches `DBDClockOverlay.exe` to the release.

## License

MIT
