"""Pure image helpers: region maths, cropping, icon fingerprints and template libraries.

Works on numpy RGB arrays (H, W, 3). No Windows or game dependencies, so it is unit-tested.
"""
from __future__ import annotations

import hashlib
from dataclasses import dataclass
from pathlib import Path

import numpy as np
from PIL import Image

FP = 32  # fingerprint size


# ---------- regions ----------

def to_pixels(box: list[float], width: int, height: int) -> tuple[int, int, int, int]:
    """[left, top, w, h] as fractions -> integer (x0, y0, x1, y1)."""
    l, t, w, h = box
    x0, y0 = int(round(l * width)), int(round(t * height))
    x1, y1 = int(round((l + w) * width)), int(round((t + h) * height))
    return max(0, x0), max(0, y0), min(width, x1), min(height, y1)


def crop(img: np.ndarray, box: list[float]) -> np.ndarray:
    h, w = img.shape[:2]
    x0, y0, x1, y1 = to_pixels(box, w, h)
    return img[y0:y1, x0:x1]


def scoreboard_boxes(spec: dict) -> list[dict]:
    """Expand the compact scoreboard spec into per-row name + perk boxes."""
    rows = []
    for r in range(spec["rows"]):
        dy = r * spec["row_step"]
        name = [spec["name"][0], spec["name"][1] + dy, spec["name"][2], spec["name"][3]]
        perks = []
        for p in range(spec.get("perks_per_row", 4)):
            b = spec["perk"]
            perks.append([b[0] + p * spec["perk_step"], b[1] + dy, b[2], b[3]])
        rows.append({"name": name, "perks": perks})
    return rows


def stacked_boxes(spec: dict) -> list[list[float]]:
    f = spec["first"]
    return [[f[0], f[1] + r * spec["row_step"], f[2], f[3]] for r in range(spec["rows"])]


# ---------- fingerprints ----------

def fingerprint(img: np.ndarray, centre: float = 0.7) -> np.ndarray:
    """Greyscale, resized, centre-cropped, z-scored vector. Robust to the
    coloured rarity background behind perk icons and to brightness changes."""
    if img.size == 0:
        return np.zeros(FP * FP, dtype=np.float32)
    g = np.asarray(Image.fromarray(img[..., :3].astype(np.uint8)).convert("L")
                   .resize((FP, FP), Image.BILINEAR), dtype=np.float32)
    m = int(FP * (1 - centre) / 2)
    g = g[m:FP - m, m:FP - m]
    v = g.ravel()
    sd = v.std()
    return ((v - v.mean()) / sd).astype(np.float32) if sd > 1e-6 else np.zeros_like(v)


def similarity(a: np.ndarray, b: np.ndarray) -> float:
    """Normalised correlation in [-1, 1]."""
    if a.shape != b.shape or not a.any() or not b.any():
        return 0.0
    return float(np.dot(a, b) / len(a))


def is_blank(img: np.ndarray, min_std: float = 12.0) -> bool:
    """Empty slot / nothing on screen: very little variation."""
    return img.size == 0 or float(img[..., :3].std()) < min_std


# ---------- libraries ----------

@dataclass
class Match:
    name: str | None
    score: float


class TemplateLibrary:
    """A folder of reference images: the file name (without extension) is the label.

    Sub-folders work as labels too (hud_templates/hooked/*.png -> "hooked").
    Files and folders starting with "_" are ignored (e.g. _unknown).
    """

    def __init__(self, folder: Path, use_subfolders: bool = False) -> None:
        self.folder = folder
        self.items: list[tuple[str, np.ndarray]] = []
        if not folder.exists():
            return
        files = folder.rglob("*.png") if use_subfolders else folder.glob("*.png")
        for f in sorted(files):
            rel = f.relative_to(folder)
            if any(part.startswith("_") for part in rel.parts):
                continue
            label = rel.parts[0] if use_subfolders and len(rel.parts) > 1 else f.stem
            try:
                arr = np.asarray(Image.open(f).convert("RGB"))
            except Exception:  # noqa: BLE001
                continue
            self.items.append((label, fingerprint(arr)))

    def __len__(self) -> int:
        return len(self.items)

    def match(self, img: np.ndarray, threshold: float = 0.75) -> Match:
        fp = fingerprint(img)
        best = Match(None, 0.0)
        for label, ref in self.items:
            s = similarity(fp, ref)
            if s > best.score:
                best = Match(label, s)
        return best if best.score >= threshold else Match(None, best.score)


def save_unknown(img: np.ndarray, folder: Path, existing: list[np.ndarray] | None = None,
                 dedupe: float = 0.92) -> Path | None:
    """Save an unrecognised crop for the user to name. Skips near-duplicates."""
    if is_blank(img):
        return None
    folder.mkdir(parents=True, exist_ok=True)
    fp = fingerprint(img)
    pool = existing if existing is not None else [
        fingerprint(np.asarray(Image.open(p).convert("RGB"))) for p in folder.glob("*.png")]
    if any(similarity(fp, e) >= dedupe for e in pool):
        return None
    name = hashlib.sha1(img.tobytes()).hexdigest()[:10]
    path = folder / f"unknown_{name}.png"
    Image.fromarray(img[..., :3].astype(np.uint8)).save(path)
    pool.append(fp)
    return path


def brightness(img: np.ndarray) -> float:
    """Mean luminance in [0, 1]."""
    if img.size == 0:
        return 0.0
    rgb = img[..., :3].astype(np.float32)
    return float((rgb @ np.array([0.299, 0.587, 0.114], dtype=np.float32)).mean() / 255.0)


class FlashDetector:
    """Detects a sudden white-out (flashlight / firecracker blind) from frame brightness."""

    def __init__(self, trigger: float = 0.82, jump: float = 0.3, release: float = 0.6) -> None:
        self.trigger, self.jump, self.release = trigger, jump, release
        self.prev: float | None = None
        self.active = False

    def update(self, level: float) -> bool:
        prev = self.prev if self.prev is not None else level
        if not self.active and level >= self.trigger and level - prev >= self.jump:
            self.active = True
        elif self.active and level <= self.release:
            self.active = False
        self.prev = level
        return self.active


# ---------- DBD-specific screen tests (calibrated on 1080p screenshots) ----------

def looks_like_perk(img: np.ndarray) -> bool:
    """A perk icon has white artwork on a coloured diamond. Empty slots and the
    killer's hidden red bar have no white pixels."""
    if img.size == 0:
        return False
    c = img[..., :3].astype(np.int16)
    white = ((c[..., 0] > 200) & (c[..., 1] > 200) & (c[..., 2] > 200)).mean()
    return bool(white >= 0.02)


def is_own_row(probe: np.ndarray) -> bool:
    """Your own row on the TAB screen has a gold/olive tint (red clearly above blue)."""
    if probe.size == 0:
        return False
    r, g, b = probe[..., :3].reshape(-1, 3).mean(axis=0)
    return bool(r - b > 12 and g - b > 8)


def parse_player_line(text: str) -> tuple[str, str]:
    """'HINAKO SHIMIZU ame 32 ms' -> ('Hinako Shimizu', 'ame').
    Character names are shown in capitals, then the player's name, then ping."""
    import re

    line = text.strip().splitlines()[0] if text.strip() else ""
    line = re.sub(r"\b\d+\s*ms\b.*$", "", line).strip()
    line = re.sub(r"^[^A-Za-z0-9]+", "", line)  # stray icon glyphs
    words = line.split()
    caps = []
    for w in words:
        if any(ch.isalpha() for ch in w) and w.upper() == w:
            caps.append(w)
        else:
            break
    character = " ".join(caps).replace("...", "").strip().title()
    player = " ".join(words[len(caps):]).strip()
    return character, player or character


def hook_bar_fraction(img: np.ndarray) -> float:
    """Share of dark-red pixels in the timer bar the HUD draws under a hooked survivor's name."""
    if img.size == 0:
        return 0.0
    c = img[..., :3].astype(np.int16)
    return float(((c[..., 0] > 60) & (c[..., 0] > c[..., 1] * 3) & (c[..., 0] > c[..., 2] * 3)).mean())


def portrait_feature(img: np.ndarray, centre: float = 0.55, n: int = 12) -> np.ndarray:
    """Small colour thumbnail of a character portrait's middle, z-scored. The same character's
    portrait on the TAB screen and in the HUD scores high (hair and skin colours carry it)."""
    if img is None or img.size == 0:
        return np.zeros(n * n * 3, dtype=np.float32)
    im = Image.fromarray(np.ascontiguousarray(img[..., :3]).astype(np.uint8))
    W, H = im.size
    m = (1 - centre) / 2
    im = im.crop((int(W * m), int(H * m), int(W * (1 - m)), int(H * (1 - m)))).resize((n, n), Image.BILINEAR)
    a = np.asarray(im, dtype=np.float32).reshape(-1)
    return (a - a.mean()) / (a.std() + 1e-6)
