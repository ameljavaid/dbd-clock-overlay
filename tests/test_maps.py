import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from dbd_clock_overlay.maps import load_maps, match_map, normalise  # noqa: E402

MAPS = load_maps(extra=Path("/nonexistent"))


def name(text):
    m = match_map(text, MAPS)
    return m.name if m else None


def test_all_maps_load_and_unique():
    names = [m.name for m in MAPS]
    assert len(names) == len(set(names)) >= 45


def test_exact_match_in_noise():
    assert name("LOADING\nTHE MACMILLAN ESTATE\nCOAL TOWER\n1/4") == "Coal Tower"


def test_accents_and_apostrophes():
    assert normalise("Léry's Memorial Institute") == "LERYS MEMORIAL INSTITUTE"
    assert name("AZAROVS RESTING PLACE") == "Azarov's Resting Place"
    assert name("Wreckers’ Yard") == "Wreckers' Yard"


def test_longest_match_wins():
    assert name("RACCOON CITY POLICE STATION EAST WING") == "Raccoon City Police Station East Wing"
    assert name("RACCOON CITY POLICE STATION") == "Raccoon City Police Station"


def test_fuzzy_misread():
    assert name("IRONW0RKS OF MISERV") == "Ironworks of Misery"
    assert name("M1DWICH ELEMENTARY SCH00L") == "Midwich Elementary School"


def test_no_false_positive_on_partial_words():
    assert name("THE GAMES ARE ON") is None
    assert name("Survivors 4  Killer 1  Bloodpoints 32000") is None


def test_user_callouts_merge(tmp_path):
    p = tmp_path / "callouts.json"
    p.write_text('{"maps":[{"name":"Coal Tower","callouts":{"12":"Main"}}]}', encoding="utf-8")
    m = {x.name: x for x in load_maps(extra=p)}
    assert m["Coal Tower"].callouts == {"12": "Main"}
