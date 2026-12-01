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
        md = self.cfg["map_detect"]
        while self.sleep(md["interval_seconds"]):
            if self.paused.is_set():
                continue
            try:
                img = screen.grab_fraction(md["region"]) if md["region"] else screen.grab()
                found = match_map(ocr.read(img), self.maps)
            except Exception as e:  # noqa: BLE001
                self.error(str(e))
                continue
            if not found or found.name == self.last:
                self.pending = None
                continue
            n = self.pending[1] + 1 if self.pending and self.pending[0] == found.name else 1
            self.pending = (found.name, n)
            if n >= md["confirm_scans"]:
                self.last, self.pending = found.name, None
                self.emit("map", found)


# ---------------- perks ----------------

@dataclass
class PerkSlot:
    name: str | None
    icon: np.ndarray | None  # RGB crop from the player's own screen
    score: float = 0.0


@dataclass
class PlayerRow:
    name: str
    perks: list[PerkSlot] = field(default_factory=list)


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

    def read(self, crop: np.ndarray) -> PerkSlot | None:
        if vision.is_blank(crop):
            return None
        m = self.lib.match(crop)
        if m.name is None and self.learn:
            vision.save_unknown(crop, self.unknown, self._unknown_pool)
        return PerkSlot(m.name, crop, m.score)


class TeammatePerksWorker(Worker):
    """Waits for a TAB press, then reads the player list once (name + 4 perk icons per row)."""

    def __init__(self, events, cfg) -> None:
        super().__init__(events, cfg)
        self.trigger = threading.Event()

    def run(self) -> None:
        from .sources import Ocr, Screen

        try:
            screen = Screen(self.cfg["monitor"])
        except Exception as e:  # noqa: BLE001
            return self.error(f"screen unavailable ({e})")
        try:
            ocr = Ocr()
        except Exception:  # noqa: BLE001
            ocr = None
        pcfg = self.cfg["panels"]["teammate_perks"]
        reader = PerkReader(pcfg["learn_unknown_icons"])
        layout = vision.scoreboard_boxes(self.cfg["regions"]["scoreboard"])
        while not self.stop_flag.is_set():
            if not self.trigger.wait(0.5):
                continue
            self.trigger.clear()
            if self.paused.is_set():
                continue
            reader.reload()
            time.sleep(pcfg["read_delay_ms"] / 1000)
            best: list[PlayerRow] = []
            for _ in range(3):  # a few frames; keep the read that found the most perks
                frame = screen.grab()
                rows = self._read(frame, layout, reader, ocr)
                if sum(len(r.perks) for r in rows) > sum(len(r.perks) for r in best):
                    best = rows
                time.sleep(0.15)
            if best:
                self.emit("teammates", best)
            else:
                self.emit("status", "Perks: nothing read - is the player list open? (F7 saves a calibration shot)")

    @staticmethod
    def _read(frame, layout, reader: PerkReader, ocr) -> list[PlayerRow]:
        rows = []
        for i, row in enumerate(layout):
            slots = [s for s in (reader.read(vision.crop(frame, b)) for b in row["perks"]) if s]
            if not slots:
                continue
            name = ""
            if ocr is not None:
                try:
                    name = ocr.read(vision.crop(frame, row["name"])).strip().splitlines()[0]
                except Exception:  # noqa: BLE001
                    name = ""
            rows.append(PlayerRow(name or f"Player {i + 1}", slots))
        return rows


class OwnPerksWorker(Worker):
    """Chaos Shuffle: reads your own four perks from the in-match HUD."""

    def run(self) -> None:
        from .sources import Screen

        try:
            screen = Screen(self.cfg["monitor"])
        except Exception as e:  # noqa: BLE001
            return self.error(f"screen unavailable ({e})")
        reader = PerkReader(learn=True)
        last_names: list | None = None
        interval = self.cfg["panels"]["chaos_shuffle"]["interval_seconds"]
        while self.sleep(interval):
            if self.paused.is_set():
                continue
            frame = screen.grab()
            slots = [reader.read(vision.crop(frame, b)) for b in self.cfg["regions"]["own_perks"]]
            slots = [s for s in slots if s]
            names = [s.name for s in slots]
            if slots and names != last_names:
                last_names = names
                self.emit("own_perks", slots)


# ---------------- HUD assist ----------------

class HudWorker(Worker):
    """Compares each survivor portrait with the player's own captured examples
    (hud_templates/<state>/*.png, e.g. hooked, dying, caged) and reports states."""

    def run(self) -> None:
        from .sources import Screen

        try:
            screen = Screen(self.cfg["monitor"])
        except Exception as e:  # noqa: BLE001
            return self.error(f"screen unavailable ({e})")
        pcfg = self.cfg["panels"]["hud_assist"]
        folder = data_dir("hud_templates")
        for state in ("hooked", "dying", "caged", "injured"):
            (folder / state).mkdir(exist_ok=True)
        boxes = vision.stacked_boxes(self.cfg["regions"]["hud_portraits"])
        lib = vision.TemplateLibrary(folder, use_subfolders=True)
        if not len(lib):
            self.emit("status", "HUD assist: no examples yet - see docs/CALIBRATION.md")
        last = None
        while self.sleep(pcfg["interval_seconds"]):
            if self.paused.is_set() or not len(lib):
                continue
            frame = screen.grab()
            states = [lib.match(vision.crop(frame, b), pcfg["match_threshold"]).name for b in boxes]
            if states != last:
                last = states
                self.emit("hud", list(zip(boxes, states)))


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
