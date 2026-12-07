"""Background workers. Each reads the screen or audio and posts events to the UI queue.

Events are tuples: (kind, payload). The Tk thread is the only one that draws.
"""
from __future__ import annotations

import queue
import threading
import time
from dataclasses import dataclass, field
from pathlib import Path

import numpy as np

from . import vision
from .maps import MapInfo, app_dir, match_map, normalise


def log(msg: str) -> None:
    """Append a line to overlay.log next to the exe (for bug reports)."""
    try:
        from .maps import app_dir
        with open(app_dir() / "overlay.log", "a", encoding="utf-8") as f:
            f.write(time.strftime("%Y-%m-%d %H:%M:%S ") + msg + "\n")
    except Exception:  # noqa: BLE001
        pass


def data_dir(name: str) -> Path:
    p = app_dir() / name
    p.mkdir(parents=True, exist_ok=True)
    return p


class Worker(threading.Thread):
    def __init__(self, events: queue.Queue, cfg: dict) -> None:
        super().__init__(daemon=True)
        self.events, self.cfg = events, cfg
        self.stop_flag = threading.Event()
        self.paused = threading.Event()

    def emit(self, kind: str, payload=None) -> None:
        self.events.put((kind, payload))

    def error(self, msg: str) -> None:
        self.emit("status", f"{self.__class__.__name__}: {msg}")

    def sleep(self, s: float) -> bool:
        """Sleep; returns False if we should stop."""
        return not self.stop_flag.wait(s)

    def stop(self) -> None:
        self.stop_flag.set()


# ---------------- map ----------------

END_MARKERS = ("BLOODPOINTS EARNED", "MATCH SCOREBOARD", "ONLINE SURVIVOR RANK", "ONLINE KILLER RANK",
               "PLAY AS SURVIVOR", "PLAY AS KILLER")


def is_match_end(text: str) -> bool:
    """The post-match screens (bloodpoints, rank, scoreboard) end the match."""
    t = normalise(text)
    return any(normalise(m) in t for m in END_MARKERS)

class MapWorker(Worker):
    def __init__(self, events, cfg, maps: list[MapInfo]) -> None:
        super().__init__(events, cfg)
        self.maps = maps
        self.last: str | None = None
        self.pending: tuple[str, int] | None = None

    def run(self) -> None:
        from .sources import Ocr, Screen

        try:
            screen, ocr = Screen(self.cfg["monitor"]), Ocr()
        except Exception as e:  # noqa: BLE001
            return self.error(f"unavailable ({e})")
        from .sources import game_in_front

        md = self.cfg["map_detect"]
        while self.sleep(md["interval_seconds"]):
            if self.paused.is_set() or not game_in_front():
                continue          # never read other apps (a browser or chat full of map names)
            try:
                img = screen.grab_fraction(md["region"]) if md["region"] else screen.grab()
                text = ocr.read(img)
                if is_match_end(text):
                    self.last, self.pending = None, None
                    self.emit("match_end")
                    continue
                found = match_map(text, self.maps)
            except Exception as e:  # noqa: BLE001
                self.error(str(e))
                continue
            if not found or found.name == self.last or self.last is not None:
                self.pending = None    # one map per match: kept until the match ends (TAB can still correct it)
                continue
            n = self.pending[1] + 1 if self.pending and self.pending[0] == found.name else 1
            self.pending = (found.name, n)
            if n >= md["confirm_scans"]:
                self.last, self.pending = found.name, None
                self.emit("map", found)


# ---------------- perks (TAB screen) ----------------

@dataclass
class PerkSlot:
    name: str | None
    icon: np.ndarray | None  # RGB crop from the player's own screen
    score: float = 0.0


@dataclass(eq=False)
class PlayerRow:
    name: str            # player (account) name, e.g. "Arthyar ;0"
    perks: list[PerkSlot] = field(default_factory=list)
    character: str = ""
    is_you: bool = False
    portrait: np.ndarray | None = None   # character portrait on the TAB screen, to match the HUD row


class PerkReader:
    """Shared perk recognition against the local perk_library/ folder."""

    def __init__(self, learn: bool) -> None:
        self.folder = data_dir("perk_library")
        self.unknown = self.folder / "_unknown"
        self.learn = learn
        self.reload()

    def reload(self) -> None:
        self.lib = vision.TemplateLibrary(self.folder)
        self._unknown_pool: list[np.ndarray] = []

    def read(self, crop: np.ndarray, require_white: bool = True) -> PerkSlot | None:
        if require_white and not vision.looks_like_perk(crop):
            return None
        if not require_white and vision.is_blank(crop):
            return None
        m = self.lib.match(crop)
        if m.name is None and self.learn:
            vision.save_unknown(crop, self.unknown, self._unknown_pool)
        return PerkSlot(m.name, crop, m.score)


def read_scoreboard(frame: np.ndarray, regions: dict, reader: PerkReader, ocr) -> list[PlayerRow]:
    spec = regions["scoreboard"]
    rows: list[PlayerRow] = []
    for i, row in enumerate(vision.scoreboard_boxes(spec)):
        slots = [s for s in (reader.read(vision.crop(frame, b)) for b in row["perks"]) if s]
        if not slots:
            continue
        probe = spec["own_row_probe"]
        probe = [probe[0], probe[1] + i * spec["row_step"], probe[2], probe[3]]
        character, player = "", f"Player {i + 1}"
        if ocr is not None:
            try:
                character, player = vision.parse_player_line(ocr.read(vision.crop(frame, row["name"])))
                player = player or f"Player {i + 1}"
            except Exception:  # noqa: BLE001
                pass
        pic = vision.crop(frame, probe)
        rows.append(PlayerRow(player, slots, character, vision.is_own_row(pic), pic))
    return rows


def assign_to_hud(rows: list[PlayerRow], hud_names: list[str],
                  hud_portraits: list[np.ndarray] | None = None) -> list[PlayerRow | None]:
    """Line up TAB rows with the HUD survivor list (row 0 of the HUD is you).
    Names first (when OCR read them), then the character portrait, then TAB order."""
    from .maps import normalise as n

    mates = [r for r in rows if not r.is_you]
    out: list[PlayerRow | None] = [None] * len(hud_names)
    left = list(mates)
    for idx, hud in enumerate(hud_names):
        if idx == 0 or not hud.strip():
            continue
        key = n(hud)
        for r in left:
            rk = n(r.name)
            if rk and not rk.startswith("player ") and (rk in key or key in rk or key.split(" ")[0] == rk.split(" ")[0]):
                out[idx] = r
                left.remove(r)
                break
    if hud_portraits and left:                    # same character art on the TAB screen and in the HUD
        pairs = []
        for idx in range(1, len(out)):
            if out[idx] is not None or idx >= len(hud_portraits) or hud_portraits[idx] is None:
                continue
            a = vision.portrait_feature(hud_portraits[idx])
            for r in left:
                if r.portrait is not None and r.portrait.size:
                    pairs.append((float(np.dot(a, vision.portrait_feature(r.portrait))) / a.size, idx, id(r), r))
        for score, idx, _, r in sorted(pairs, key=lambda t: -t[0]):
            if score < 0.55 or out[idx] is not None or r not in left:
                continue
            out[idx] = r
            left.remove(r)
    for idx in range(1, len(out)):  # anything unmatched: fill in order
        if out[idx] is None and left:
            out[idx] = left.pop(0)
    return out


class TabWorker(Worker):
    """On a TAB press: reads every survivor's perks, your own row and the map name,
    then lines teammates up with the names in the in-match HUD."""

    def __init__(self, events, cfg, maps: list[MapInfo]) -> None:
        super().__init__(events, cfg)
        self.trigger = threading.Event()
        self.maps = maps
        self.locked = False      # perks already read this match: only the map is read on later TABs

    def run(self) -> None:
        from .sources import Ocr, Screen

        try:
            screen = Screen(self.cfg["monitor"])
        except Exception as e:  # noqa: BLE001
            return self.error(f"screen unavailable ({e})")
        try:
            ocr = Ocr()
        except Exception as e:  # noqa: BLE001
            log(f"OCR unavailable for TAB reads: {e!r}")
            ocr = None
        pcfg = self.cfg["panels"]["teammate_perks"]
        reader = PerkReader(pcfg["learn_unknown_icons"])
        regions = self.cfg["regions"]
        while not self.stop_flag.is_set():
            if not self.trigger.wait(0.5):
                continue
            self.trigger.clear()
            if self.paused.is_set():
                continue
            from .sources import game_in_front
            if not game_in_front():
                continue      # TAB pressed in another app (browser, Discord...) - not the game
            reader.reload()
            time.sleep(pcfg["read_delay_ms"] / 1000)
            best: list[PlayerRow] = []
            frame = None
            for _ in range(3):  # a few frames; keep the read that found the most perks
                f = screen.grab()
                rows = read_scoreboard(f, regions, reader, None)
                if sum(len(r.perks) for r in rows) > sum(len(r.perks) for r in best):
                    best, frame = rows, f
                time.sleep(0.12)
            if not best or frame is None:
                continue  # TAB pressed somewhere else (lobby, chat) - ignore quietly
            if self.locked:
                if ocr is not None:
                    try:
                        found = match_map(ocr.read(vision.crop(frame, regions["scoreboard_map"])), self.maps)
                        if found:
                            self.emit("map_tab", found)
                    except Exception:  # noqa: BLE001
                        pass
                continue
            best = read_scoreboard(frame, regions, reader, ocr)  # names only on the best frame
            if ocr is not None:
                try:
                    found = match_map(ocr.read(vision.crop(frame, regions["scoreboard_map"])), self.maps)
                    if found:
                        self.emit("map_tab", found)
                except Exception:  # noqa: BLE001
                    pass
            self.emit("teammates", best)
            # Put the perks beside the HUD names straight away (TAB order); the name match below refines it.
            n_hud = self.cfg["regions"]["hud_names"].get("rows", 4)
            self.emit("hud_rows", assign_to_hud(best, [""] * n_hud))
            you = next((r for r in best if r.is_you), None)
            # No highlighted survivor row means you're the killer this match.
            self.emit("role", "survivor" if you else "killer")
            if you:
                self.emit("own_perks", you.perks)
            self._match_hud(screen, ocr, best)

    def _match_hud(self, screen, ocr, rows: list[PlayerRow]) -> None:
        boxes = vision.stacked_boxes(self.cfg["regions"]["hud_names"])
        pboxes = vision.stacked_boxes(self.cfg["regions"]["hud_portraits"])
        pics = None
        for _ in range(12):  # wait for TAB to close, then read the HUD names
            if self.stop_flag.wait(0.7) or self.trigger.is_set():
                return
            frame = screen.grab()
            names = []
            for b in boxes:
                try:
                    names.append(ocr.read(vision.crop(frame, b)).strip().splitlines()[0] if ocr else "")
                except Exception:  # noqa: BLE001
                    names.append("")
            pics = [vision.crop(frame, b) for b in pboxes]
            if sum(1 for x in names[1:] if x) >= 1:
                self.emit("hud_rows_final", assign_to_hud(rows, names, pics))
                return
        self.emit("hud_rows_final", assign_to_hud(rows, [""] * len(boxes), pics))


# ---------------- HUD assist ----------------

class HudWorker(Worker):
    """Watches the survivor list in the HUD. Hooked is spotted from the red timer bar
    under a name (no set-up needed). Other states use the player's own captured
    examples in hud_templates/<state>/*.png (dying, caged, injured)."""

    def run(self) -> None:
        from .sources import Screen

        try:
            screen = Screen(self.cfg["monitor"])
        except Exception as e:  # noqa: BLE001
            return self.error(f"screen unavailable ({e})")
        pcfg = self.cfg["panels"]["hud_assist"]
        regions = self.cfg["regions"]
        folder = data_dir("hud_templates")
        for state in ("dying", "caged", "injured"):
            (folder / state).mkdir(exist_ok=True)
        portraits = vision.stacked_boxes(regions["hud_portraits"])
        bars = vision.stacked_boxes(regions["hud_status_bar"])
        lib = vision.TemplateLibrary(folder, use_subfolders=True)
        last = None
        while self.sleep(pcfg["interval_seconds"]):
            if self.paused.is_set():
                continue
            frame = screen.grab()
            states = []
            for p, b in zip(portraits, bars):
                if vision.hook_bar_fraction(vision.crop(frame, b)) >= pcfg["hook_bar_threshold"]:
                    states.append("hooked")
                elif len(lib):
                    states.append(lib.match(vision.crop(frame, p), pcfg["match_threshold"]).name)
                else:
                    states.append(None)
            if states != last:
                last = states
                self.emit("hud", list(zip(portraits, states)))


# ---------------- flash dimmer ----------------

class FlashWorker(Worker):
    def run(self) -> None:
        from .sources import Screen

        try:
            screen = Screen(self.cfg["monitor"])
        except Exception as e:  # noqa: BLE001
            return self.error(f"screen unavailable ({e})")
        p = self.cfg["panels"]["flash_dimmer"]
        det = vision.FlashDetector(p["trigger_brightness"], p["jump"])
        on = False
        while self.sleep(0.08):
            if self.paused.is_set():
                continue
            level = vision.brightness(screen.grab_fraction([0.3, 0.3, 0.4, 0.4])[::4, ::4])
            now = det.update(level)
            if now != on:
                on = now
                self.emit("flash", on)


# ---------------- captions ----------------

class CaptionWorker(Worker):
    def run(self) -> None:
        from .audio_match import CaptionMatcher
        from .sources import Loopback

        p = self.cfg["panels"]["captions"]
        matcher = CaptionMatcher(threshold=p["threshold"])
        n = matcher.load_folder(data_dir("sound_captions"))
        if not n:
            return self.emit("status", "Captions: add .wav clips to sound_captions/ (see docs/CAPTIONS.md)")
        try:
            loop = Loopback()
        except Exception as e:  # noqa: BLE001
            return self.error(f"audio capture unavailable ({e})")
        try:
            while not self.stop_flag.is_set():
                chunk = loop.read()
                if self.paused.is_set():
                    continue
                for hit in matcher.feed(chunk, loop.rate):
                    self.emit("caption", hit)
        finally:
            loop.close()


# ---------------- calibration ----------------

def save_calibration(cfg: dict) -> Path:
    """Full screenshot + every configured region crop, into captures/<timestamp>/."""
    from PIL import Image

    from .sources import Screen

    out = data_dir("captures") / time.strftime("%Y%m%d-%H%M%S")
    out.mkdir(parents=True, exist_ok=True)
    frame = Screen(cfg["monitor"]).grab()
    Image.fromarray(frame).save(out / "screen.png")
    regions = cfg["regions"]
    for r, row in enumerate(vision.scoreboard_boxes(regions["scoreboard"])):
        Image.fromarray(vision.crop(frame, row["name"])).save(out / f"scoreboard_row{r + 1}_name.png")
        for p, b in enumerate(row["perks"]):
            Image.fromarray(vision.crop(frame, b)).save(out / f"scoreboard_row{r + 1}_perk{p + 1}.png")
    for p, b in enumerate(regions["own_perks"]):
        Image.fromarray(vision.crop(frame, b)).save(out / f"own_perk{p + 1}.png")
    for r, b in enumerate(vision.stacked_boxes(regions["hud_portraits"])):
        Image.fromarray(vision.crop(frame, b)).save(out / f"portrait{r + 1}.png")
    return out


def player_key(name: str) -> str:
    return normalise(name)
