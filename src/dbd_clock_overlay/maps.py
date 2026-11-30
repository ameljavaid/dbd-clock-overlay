"""Map list loading and matching OCR text to a map name. Pure Python, no Windows deps."""
from __future__ import annotations

import difflib
import json
import re
import sys
import unicodedata
from dataclasses import dataclass, field
from pathlib import Path


@dataclass
class MapInfo:
    name: str
    realm: str
    callouts: dict[str, str] = field(default_factory=dict)
    aliases: list[str] = field(default_factory=list)

    @property
    def keys(self) -> list[str]:
        return [normalise(self.name)] + [normalise(a) for a in self.aliases]


def normalise(text: str) -> str:
    """Uppercase, strip accents and punctuation, collapse spaces. "Léry's" -> "LERYS"."""
    text = unicodedata.normalize("NFKD", text)
    text = "".join(c for c in text if not unicodedata.combining(c))
    text = text.upper().replace("'", "").replace("’", "")
    text = re.sub(r"[^A-Z0-9]+", " ", text)
    return re.sub(r"\s+", " ", text).strip()


def app_dir() -> Path:
    """Folder next to the .exe (or the project root when run from source)."""
    if getattr(sys, "frozen", False):
        return Path(sys.executable).parent
    return Path(__file__).resolve().parents[2]


def bundled_maps_path() -> Path:
    base = Path(getattr(sys, "_MEIPASS", Path(__file__).parent))
    p = base / "maps.json"
    return p if p.exists() else Path(__file__).parent / "maps.json"


def load_maps(extra: Path | None = None) -> list[MapInfo]:
    """Load bundled maps, then merge a user 'callouts.json' (same format) on top by map name."""
    data = json.loads(bundled_maps_path().read_text(encoding="utf-8"))
    maps = {m["name"]: MapInfo(m["name"], m.get("realm", ""), dict(m.get("callouts", {})),
                               list(m.get("aliases", []))) for m in data["maps"]}
    extra = extra or app_dir() / "callouts.json"
    if extra.exists():
        user = json.loads(extra.read_text(encoding="utf-8"))
        for m in user.get("maps", []):
            if m["name"] in maps:
                cur = maps[m["name"]]
                cur.callouts.update(m.get("callouts", {}))
                cur.aliases += m.get("aliases", [])
                if m.get("realm"):
                    cur.realm = m["realm"]
            else:
                maps[m["name"]] = MapInfo(m["name"], m.get("realm", ""),
                                          dict(m.get("callouts", {})), list(m.get("aliases", [])))
    return list(maps.values())


def match_map(ocr_text: str, maps: list[MapInfo], threshold: float = 0.86) -> MapInfo | None:
    """Find the map named in a block of OCR text.

    Exact (normalised) substring matches win; the longest one is used so
    "Raccoon City Police Station East Wing" beats "Raccoon City Police Station".
    Otherwise each OCR line is fuzzy-matched to catch small misreads.
    """
    full = f" {normalise(ocr_text)} "
    best: tuple[int, MapInfo] | None = None
    for m in maps:
        for k in m.keys:
            if k and f" {k} " in full and (best is None or len(k) > best[0]):
                best = (len(k), m)
    if best:
        return best[1]

    lines = [normalise(l) for l in ocr_text.splitlines()]
    lines = [l for l in lines if len(l) >= 6]
    scored: tuple[float, MapInfo] | None = None
    for line in lines:
        for m in maps:
            for k in m.keys:
                r = difflib.SequenceMatcher(None, line, k).ratio()
                if r >= threshold and (scored is None or r > scored[0]):
                    scored = (r, m)
    return scored[1] if scored else None
