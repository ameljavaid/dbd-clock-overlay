# Contributing

## Adding or fixing callouts

1. Edit `src/dbd_clock_overlay/maps.json`.
2. Find the map and fill in `callouts` with hour → short label (keep labels to 1–3 words):
   ```json
   {"realm": "The MacMillan Estate", "name": "Coal Tower", "callouts": {"12": "Main", "3": "Tower", "6": "Shack"}}
   ```
3. Say in your PR where the convention comes from (a comp league ruleset, your team's standard, and so on) and which way 12 o'clock points. That way everyone uses the same orientation.
4. Check it with `python -m dbd_clock_overlay --demo "Coal Tower"`.

Please don't add map images or other game artwork. Text labels only.

## New maps

When a new map releases, add an entry with its exact in-game name and realm. If OCR struggles with the name, add `"aliases"`.

## Code

Run `pytest -q tests` before opening a PR. Keep the tool screen-only: no memory reading, injection or game-file changes will be accepted.
