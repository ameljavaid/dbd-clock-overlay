# Perk library

The repo doesn't ship game artwork, so the overlay learns perk icons from your own screen.

1. Play with **Teammate Perks** on (it's on by default) and press **TAB** in matches. Every survivor's perks are read, including yours.
2. Any icon it doesn't recognise is saved to `perk_library/_unknown/`.
3. Move each icon up into `perk_library/` and **rename it to the perk's name**, e.g. `Dead Hard.png`. Repeats are skipped automatically.
4. From then on, that perk is recognised by name. Changes are picked up the next time you press TAB.

Until a perk is named, the overlay still shows its **icon** (cropped live from your screen) and labels it "Unknown perk".

## Summaries (detail level 3)

`perk_library/descriptions.json`:

```json
{
  "Dead Hard": "Your own one-line summary of what the perk does."
}
```

Please write summaries **in your own words**. Don't paste the game's or the wiki's text. Keep them short (one line) so they fit on screen.

## Sharing a library

Your library contains crops of game artwork, so it isn't committed to this repo. Share `descriptions.json` (your own words) as a pull request.
