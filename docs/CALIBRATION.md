# Calibration

DBD's layout changes with resolution, HUD scale and UI updates, so the areas the overlay reads are set in `config.json` → `regions`. Each box is `[left, top, width, height]` as **fractions of the screen** (0–1). The shipped values are calibrated from 1920×1080 screenshots at the default UI and HUD scale, and work on any 16:9 screen at default scale. If you've changed the in-game UI/HUD scale, or use an ultrawide, you'll need to adjust them.

1. In a match, open the player list (TAB), then open the menu (**Shift + =**) and click **Save calibration screenshot**. A folder appears in `captures/` with `screen.png` plus a crop of every configured box (`scoreboard_row1_perk1.png`, `own_perk1.png`, `portrait1.png`, …).
2. Open the crops. Each perk crop should hold one whole perk icon. Each name crop should hold one player name.
3. Adjust `regions` in `config.json` and repeat until they line up. For the scoreboard, set row 1 and then `row_step` (gap between rows) and `perk_step` (gap between perks).
4. Please share working values for your resolution in an issue, so the defaults get better for everyone.

## HUD Assist examples

HUD Assist recognises portrait states from examples you capture:

1. When a teammate is down, caged or injured, click **Save calibration screenshot** in the menu.
2. Copy it into `hud_templates/dying/`, `caged/` or `injured/`.
   **Hooked** doesn't need examples: it's detected from the red timer bar under the player's name.
3. Two or three examples per state is usually enough. Restart the overlay after adding them.
