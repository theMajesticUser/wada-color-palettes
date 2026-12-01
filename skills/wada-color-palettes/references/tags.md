# Tag definitions

Tags are computed by `tag_palette()` in `scripts/wada.py` from each color's CIELAB
lightness **L\*** (0–100), chroma **C\*** (colorfulness), and hue angle **h°**.
"Chromatic" colors are those with C\* ≥ 12. They're heuristics, not the book's own
categories — always sanity-check with `preview`.

| Tag | Rule (simplified) | Typical use |
|---|---|---|
| `light` | mean L\* ≥ 70 | airy, minimal sites |
| `dark` | mean L\* ≤ 45 | moody, luxury, editorial |
| `pastel` | mean L\* ≥ 72 and every C\* ≤ 45 | wellness, baby, bakery |
| `soft` | mean L\* ≥ 55, mean C\* 15–40, not vibrant | calm brands, portfolios |
| `muted` | mean C\* ≤ 22 | serious, minimal, architecture |
| `vibrant` | mean C\* ≥ 50 or any C\* ≥ 80 | startups, sport, kids |
| `high-contrast` | L\* range ≥ 55 | strong hierarchy, posters |
| `low-contrast` | L\* range ≤ 20 | backgrounds, illustration; needs derived text |
| `bold` | has a color with L\* < 25 **and** one > 85 | punchy, graphic |
| `warm` | all chromatic hues in reds/oranges/yellows | food, hospitality |
| `cool` | all chromatic hues in greens-blues-violets | tech, health, finance |
| `warm-cool` | mixes warm and cool hues | balanced, playful |
| `analogous` | chromatic hues within a 35° arc | harmonious, gentle |
| `complementary` | two hues ~150–210° apart | energetic contrast |
| `earthy` | mostly ochre/brown/olive hues at mid lightness, moderate chroma | craft, coffee, outdoors |
| `natural` | at least half the colors are greens/teals | eco, gardening |
| `romantic` | pastel with light pinks/roses | weddings, beauty |
| `neutral` | no chromatic colors | rare |
