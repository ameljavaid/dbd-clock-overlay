# DBD Clock Overlay

A free, open-source Windows overlay for **Dead by Daylight**. It works like the Xbox Game Bar: transparent panels you can show, hide and move, with one key to turn them all on or off.

> Fan-made and not affiliated with, endorsed by or sponsored by Behaviour Interactive.

| Panel | What it does | Default |
|---|---|---|
| **Map Clock** | A top-down map of the match you're in, top right like a GTA/COD minimap: soft outline, numbered tiles and clock callouts. It detects the map from the loading screen or TAB, and can hide itself when you play killer. | **On** |
| **Teammate Perks** | Press TAB once in a match: it reads the player list and shows each teammate's perks beside their name in the HUD, for the rest of the match. | **On** |
| Chaos Shuffle | Shows your own random perks with names and short summaries. | Off |
| HUD Assist | Bold coloured rings and labels on survivor portraits. Hooked is detected automatically; **DOWN**, **CAGED** and **INJURED** use examples you capture. | Off |
| Sound Captions | Subtitles for game sounds, e.g. `[GUN COCKS] ▶`, with left/right direction. For deaf and hard-of-hearing players. | Off |
| Flash Dimmer | Softens sudden white-out flashes (light sensitivity). | Off |

Turn panels on or off in the **Shift + =** menu.

## How it works, and what it never does

- It draws one **transparent, click-through window** over your screen.
- It **reads screen pixels** (and, for captions, the **sound your speakers play**). It recognises text with Windows' built-in OCR and compares images with ones saved on your own PC.
- It **never** reads or writes game memory, injects anything, hooks DirectX, sends keypresses, or changes game files. It watches the keyboard only to see your menu hotkey and when you press TAB. Your keys still reach the game exactly as typed.
- It only shows information that's already on your screen or coming out of your speakers.

**Use at your own risk.** This tool isn't approved or whitelisted by Behaviour. Their rules forbid third-party tools that give an unfair advantage unless they're whitelisted, so no one can promise you won't be banned.

## Install

1. Download `DBDClockOverlay.exe` from [Releases](../../releases).
2. Set DBD to **Borderless** or **Windowed**. Overlays can't draw over exclusive fullscreen.
3. Run it. It creates `config.json`, `perk_library/`, `hud_templates/`, `sound_captions/` and `captures/` next to the exe.

Requires Windows 10 or 11 with an OCR language installed. English is installed by default on English Windows.

## The menu: **Shift + =**

Press **Shift + =** in game to open the overlay menu, like the Xbox Game Bar or Discord overlay. Press it again (or Esc) to close it and go back to the game.

- **Drag** any panel to move it, and **scroll** over it to resize it. You can also use the Size slider.
- **Lock** a panel so it can't be moved or resized by accident.
- **On / Show** per panel, plus perk **detail level**: icons → + names → + summaries.
- **Colours:** pick your own colours for the hooked/down/caged/injured outlines, captions and the clock.
- **Hotkeys:** click *Change* and press a new combo. A combo always needs Shift, Ctrl or Alt, so it can't be hit by accident mid-game.
- **Map:** auto-detect, or pick one manually.
- **Edit callouts:** tick *Edit callouts* and drag any number, S/M or Top/Bot Mid onto a tile. It snaps and saves to `callout_layouts.json`, and *Reset map* undoes it. Share good layouts as a pull request.

| Default key | Action |
|---|---|
| **Shift + =** | Open / close the menu |
| **Shift + -** | Hide / show all panels |
| TAB (the game's own key) | The overlay reads the player list while it's open |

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

## Credits

- **Clock callout system:** the community standard (12 sections around the map, M = main building, S = shack) popularised by CompDBD and Hens' community. Where each number sits on each map follows the widely used community callout maps at [hens333.com/callouts](https://hens333.com/callouts). Map shapes and sizes come from the map outlines on the [Dead by Daylight wiki](https://deadbydaylight.wiki.gg). The drawing style and the even 'clock face' spacing are our own, and none of their images are included.
- **Fonts:** Montserrat (map numbers and labels) and Inter Display, both under the SIL Open Font Licence; the licence files ship in `src/dbd_clock_overlay/fonts`.
- **Maps with more than one version** (Coal Tower I/II, Badham Preschool I–V and so on): press **Shift + 0** to step to the next layout.
- **Map shapes:** our own simplified outlines, measured from each map's published size and outline on the [Dead by Daylight Wiki](https://deadbydaylight.fandom.com) (CC BY-SA).
- No game files, artwork or other people's images are included.

## Support the project

The overlay is **free and always will be**. Every feature is free for everyone, and donating doesn't unlock anything.
If it helps you and you'd like to say thanks, you can [buy me a coffee on Ko-fi](https://ko-fi.com/e30ame) ☕

## License

MIT
