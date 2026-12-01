import sys
from pathlib import Path

import numpy as np
from PIL import Image

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from dbd_clock_overlay import vision  # noqa: E402
from dbd_clock_overlay.audio_match import CaptionMatcher  # noqa: E402
from dbd_clock_overlay.config import DEFAULTS, load_config  # noqa: E402

RNG = np.random.default_rng(0)


def icon(seed, bg=(40, 40, 40)):
    r = np.random.default_rng(seed)
    img = np.zeros((64, 64, 3), np.uint8)
    img[:] = bg
    for _ in range(6):
        x, y = r.integers(10, 50, 2)
        img[y:y + 10, x:x + 10] = r.integers(80, 255, 3)
    return img


def test_regions_and_layouts():
    assert vision.to_pixels([0.5, 0.5, 0.25, 0.25], 1920, 1080) == (960, 540, 1440, 810)
    rows = vision.scoreboard_boxes(DEFAULTS["regions"]["scoreboard"])
    assert len(rows) == 4 and len(rows[0]["perks"]) == 4
    assert rows[1]["name"][1] > rows[0]["name"][1]
    assert len(vision.stacked_boxes(DEFAULTS["regions"]["hud_portraits"])) == 4


def test_icon_library_matches_despite_background_and_brightness(tmp_path):
    for i, n in enumerate(["Alpha Perk", "Beta Perk", "Gamma Perk"]):
        Image.fromarray(icon(i)).save(tmp_path / f"{n}.png")
    (tmp_path / "_unknown").mkdir()
    Image.fromarray(icon(99)).save(tmp_path / "_unknown" / "x.png")
    lib = vision.TemplateLibrary(tmp_path)
    assert len(lib) == 3
    probe = np.clip(icon(1, bg=(90, 20, 120)).astype(int) * 0.8 + 10, 0, 255).astype(np.uint8)
    probe = np.asarray(Image.fromarray(probe).resize((48, 48)))
    assert lib.match(probe).name == "Beta Perk"
    assert lib.match(icon(55)).name is None


def test_unknown_saving_dedupes(tmp_path):
    a = vision.save_unknown(icon(5), tmp_path)
    b = vision.save_unknown(icon(5), tmp_path)
    assert a is not None and b is None
    assert vision.save_unknown(np.zeros((40, 40, 3), np.uint8), tmp_path) is None


def test_hud_subfolder_labels(tmp_path):
    (tmp_path / "hooked").mkdir()
    Image.fromarray(icon(7)).save(tmp_path / "hooked" / "a.png")
    lib = vision.TemplateLibrary(tmp_path, use_subfolders=True)
    assert lib.match(icon(7)).name == "hooked"


def test_flash_detector():
    f = vision.FlashDetector()
    seq = [0.3, 0.32, 0.95, 0.9, 0.7, 0.5, 0.4]
    out = [f.update(x) for x in seq]
    assert out == [False, False, True, True, True, False, False]
    g = vision.FlashDetector()
    assert not any(g.update(x) for x in [0.85, 0.86, 0.87])  # bright map, no jump


def chirp(sec, f0, f1, rate=48000):
    t = np.linspace(0, sec, int(sec * rate), endpoint=False)
    return np.sin(2 * np.pi * (f0 + (f1 - f0) * t / sec / 2) * t).astype(np.float32)


def test_caption_matcher_finds_sound_and_direction():
    rate = 48000
    m = CaptionMatcher(threshold=0.7)
    m.add("GUN COCKS", chirp(0.4, 800, 3000), rate)
    m.add("GEN DONE", chirp(0.6, 200, 400), rate)
    noise = RNG.normal(0, 0.05, (rate * 2, 2)).astype(np.float32)
    stream = noise.copy()
    s = chirp(0.4, 800, 3000)
    start = rate
    stream[start:start + len(s), 0] += 0.1 * s   # quiet left
    stream[start:start + len(s), 1] += 0.9 * s   # loud right
    hits = []
    for i in range(0, len(stream), 2048):
        hits += m.feed(stream[i:i + 2048], rate)
    names = [h.caption for h in hits]
    assert names == ["GUN COCKS"], hits
    assert hits[0].direction == "right"


def test_caption_matcher_quiet_on_noise():
    rate = 48000
    m = CaptionMatcher(threshold=0.7)
    m.add("GUN COCKS", chirp(0.4, 800, 3000), rate)
    noise = RNG.normal(0, 0.1, (rate * 3, 2)).astype(np.float32)
    hits = []
    for i in range(0, len(noise), 2048):
        hits += m.feed(noise[i:i + 2048], rate)
    assert hits == []


def test_config_merge_keeps_defaults(tmp_path):
    p = tmp_path / "config.json"
    p.write_text('{"panels": {"clock": {"size": 300}}}')
    cfg = load_config(p)
    assert cfg["panels"]["clock"]["size"] == 300
    assert cfg["panels"]["clock"]["enabled"] is True
    assert cfg["panels"]["captions"]["enabled"] is False
    assert cfg["panels"]["teammate_perks"]["enabled"] is True
