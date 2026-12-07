import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from dbd_clock_overlay import vision  # noqa: E402
from dbd_clock_overlay.hotkeys import HotkeyEngine, is_safe, label, parse, to_names  # noqa: E402
from dbd_clock_overlay.workers import PerkSlot, PlayerRow, assign_to_hud  # noqa: E402


def test_shift_equals_fires_once_and_layout_independent():
    e, hits = HotkeyEngine(), []
    e.bind("menu", parse(["shift", "="]), lambda: hits.append("menu"))
    e.down(0xA1)  # right shift
    e.down(0xBB)  # '=' key (VK_OEM_PLUS) - arrives as '+' character, still matches
    e.down(0xBB)  # key repeat: no second fire
    e.up(0xBB)
    e.down(0xBB)  # pressed again while shift held: fires again
    e.up(0xBB), e.up(0xA1)
    assert hits == ["menu", "menu"]
    assert label(parse(["shift", "="])) == "Shift + ="


def test_plain_keys_and_extra_modifiers_do_not_fire():
    e, hits = HotkeyEngine(), []
    e.bind("menu", parse(["shift", "="]), lambda: hits.append(1))
    e.down(0xBB), e.up(0xBB)                       # '=' alone
    e.down(0xA2), e.down(0xA0), e.down(0xBB)       # ctrl+shift+=
    assert hits == []


def test_tab_trigger_only_without_modifiers():
    e, tabs = HotkeyEngine(), []
    e.on_tab = lambda: tabs.append(1)
    e.down(0x09), e.up(0x09)
    e.down(0xA4), e.down(0x09)                     # alt+tab - ignored
    assert tabs == [1]


def test_capture_rebind():
    e, got = HotkeyEngine(), []
    e.capture_next(got.append)
    e.down(0xA2), e.down(0x50)                      # ctrl+P
    assert got and label(got[0]) == "Ctrl + P" and to_names(got[0]) == ["ctrl", "P"]
    assert is_safe(got[0]) and not is_safe(parse(["="])) and not is_safe(parse(["shift"]))


def test_parse_player_line():
    assert vision.parse_player_line("HINAKO SHIMIZU ame 32 ms") == ("Hinako Shimizu", "ame")
    assert vision.parse_player_line("FENG MIN Arthyar ;0 184 ms") == ("Feng Min", "Arthyar ;0")
    assert vision.parse_player_line("® KWON TAE-YOUNG Kwon Tae-young 28 ms") == ("Kwon Tae-Young", "Kwon Tae-young")


def diamond(white=True, colour=(110, 40, 150)):
    img = np.full((54, 52, 3), 40, np.uint8)
    yy, xx = np.mgrid[:54, :52]
    mask = (abs(yy - 27) + abs(xx - 26)) < 24
    img[mask] = colour
    if white:
        img[20:34, 20:32] = 240
    return img


def test_perk_presence_and_own_row_and_hook_bar():
    assert vision.looks_like_perk(diamond())
    assert not vision.looks_like_perk(diamond(white=False, colour=(150, 20, 20)))  # killer's hidden bar
    assert vision.is_own_row(np.full((10, 10, 3), (61, 55, 38), np.uint8))
    assert not vision.is_own_row(np.full((10, 10, 3), (42, 44, 45), np.uint8))
    bar = np.full((18, 106, 3), (30, 28, 30), np.uint8)
    assert vision.hook_bar_fraction(bar) == 0
    bar[6:12, :60] = (88, 14, 11)
    assert vision.hook_bar_fraction(bar) > 0.12


def row(name, you=False):
    return PlayerRow(name, [PerkSlot(None, None)], is_you=you)


def test_assign_to_hud_matches_names_not_order():
    tab = [row("ame", True), row("Dwight Fairfield"), row("Arthyar ;0"), row("Kwon Tae-young")]
    hud = ["ame", "Kwon Tae-young", "Dwight Fairfield", "Arthyar ;0 Damn!"]  # chat bubble caught by OCR
    out = assign_to_hud(tab, hud)
    assert out[0] is None
    assert [r.name for r in out[1:]] == ["Kwon Tae-young", "Dwight Fairfield", "Arthyar ;0"]


def test_assign_to_hud_falls_back_to_order():
    tab = [row("ame", True), row("A"), row("B"), row("C")]
    out = assign_to_hud(tab, ["", "", "", ""])
    assert [r.name for r in out[1:]] == ["A", "B", "C"]


def test_match_end_markers():
    from dbd_clock_overlay.workers import is_match_end
    assert is_match_end("MATCH\nBLOODPOINTS EARNED\nOBJECTIVES")
    assert is_match_end("YOUR\nONLINE SURVIVOR RANK")
    assert not is_match_end("GRAVE OF GLENVALE - DEAD DAWG SALOON")


def test_render_map_and_strip():
    from dbd_clock_overlay import render
    img = render.render_map("Wreckers' Yard", "Autohaven Wreckers", {"12": "Main"}, 240)
    assert img.size[0] == 240 and img.mode == "RGBA"
    assert render.render_map("Not A Map", "", {}, 200).size[0] == 200      # clock-only fallback
    keyed = render.to_keyed(img)
    assert keyed.mode == "RGB"
    strip = render.render_perk_strip([np.zeros((54, 52, 3), np.uint8)] * 4, ["A", None, "C", "D"], 2, 40)
    assert strip.width > 4 * 40


def test_outlines_match_published_areas():
    from dbd_clock_overlay import render
    maps = render.outlines()
    assert len(maps) >= 39
    for name, m in maps.items():
        if not m["indoor"]:
            got = sum(r.count("#") for r in m["grid"])
            assert abs(got - m["tiles"]) <= max(4, m["tiles"] * 0.03), name


def test_user_layout_overrides(tmp_path, monkeypatch):
    from dbd_clock_overlay import render
    monkeypatch.setattr(render, "user_layouts_path", lambda: tmp_path / "callout_layouts.json")
    render.save_user_layout("Wreckers' Yard", {"12": [7.5, 1.5]})
    assert render.layout_for("Wreckers' Yard")["12"] == [7.5, 1.5]
    assert render.map_geometry("Wreckers' Yard", 260)["cols"] == 16


def test_callout_maps_render_and_are_complete():
    from dbd_clock_overlay import render
    from dbd_clock_overlay.callout_data import MAPS
    assert len(MAPS) >= 50
    for name, d in MAPS.items():
        rows, cols = len(d["grid"]), len(d["grid"][0])
        for txt, x, y in d["numbers"]:
            assert txt.isdigit() and 1 <= int(txt) <= 12
            assert 0 <= x <= cols and 0 <= y <= rows, (name, txt)
    assert render.callout_variants("Coal Tower") == ["Coal Tower", "Coal Tower II"]
    assert len(render.callout_variants("Badham Preschool")) == 5
    img = render.render_callout_map("Wreckers' Yard", 300)
    assert img.size == (300, 300)
    assert render.render_callout_map("Not A Map", 300).size == (1, 1)


def test_callout_variant_tag_and_floors():
    from dbd_clock_overlay import render as r, callout_data
    im = r.render_callout_map("Suffocation Pit", 300, variant=1)
    assert im.size == (300, 300)
    base = callout_data.MAPS["Gas Heaven"]
    callout_data.MAPS["__floors_test__"] = dict(base, floors=[dict(base, label="UPPER"), dict(base, label="LOWER")])
    try:
        im = r.render_callout_map("__floors_test__", 300)
        assert im.width == 300 and im.height > 300 and im.getbbox()     # two floors stack, panel grows taller
    finally:
        del callout_data.MAPS["__floors_test__"]


def test_every_callout_map_has_twelve_slots_and_renders():
    from dbd_clock_overlay import render as r, callout_data as cd
    for name, d in cd.MAPS.items():
        floors = d.get("floors") or [d]
        for f in floors:
            nums = [n[0] for n in f["numbers"]]
            assert len(nums) == len(set(nums)), name
            assert set(nums) <= {str(i) for i in range(1, 13)}, name
        im = r.render_callout_map(name, 300)
        assert im.width == 300 and im.getbbox(), name


def test_clock_style_rules():
    from dbd_clock_overlay import clock_style as cs
    from dbd_clock_overlay.callout_data import MAPS
    lay = cs.build(MAPS["Badham Preschool II"])
    hop = [b for b in lay["boxes"] if b[0] == "2S/HOP"]
    assert hop and all(sorted((round(b[3] - b[1], 2), round(b[4] - b[2], 2))) == [1.9, 2.6] for b in hop)
    shack = next(b for b in lay["boxes"] if b[0] == "S")
    assert round(shack[3] - shack[1], 2) == 1.5
    wy = cs.build(MAPS["Wreckers' Yard"])                  # not a long vertical map: no TOP MID / BOT MID
    assert not any(w[0] in ("TOP MID", "BOT MID") for w in wy["words"])
    for key in MAPS:
        assert cs.render_map(key, 120).getbbox(), key
