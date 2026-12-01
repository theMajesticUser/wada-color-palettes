# Wada Color Palettes: an Agent Skill

Website color schemes from **Sanzo Wada's *A Dictionary of Color Combinations*** (1933):
348 hand-picked combinations of 159 named colors. The skill turns any of them into
**accessible light + dark mode** design tokens for your site.

**[Browse all 348 palettes in light and dark mode →](https://themajesticuser.github.io/wada-color-palettes/)**

Ask your agent things like:

> "give me an earthy, calm color scheme for my pottery studio site, with dark mode"
>
> "our brand blue is #2a6f97, find Wada palettes that go with it and make Tailwind colors"
>
> "show me 5 pastel palettes as a preview"

## What it does

- **Suggests colors for you.** Describe your site in plain words ("cozy coffee shop", "calm yoga studio", "fintech dashboard, brand #2a6f97") and you get 3 different ready-made options. Each one shows its light and dark mode colors side by side, gives a short reason it fits, and the best one is marked as recommended. Say "more" for new options.
- **Finds palettes** by mood tags (`earthy`, `pastel`, `vibrant`, `dark`, `warm`, `cool`, `analogous`, `complementary`…), by color name, or by nearest match to a hex.
- **Previews** each palette as a mini website with light and dark mode side by side and contrast ratios. The gallery has mood filters, search, and a Both/Light/Dark switch.
- **Generates tokens** in **CSS variables, Tailwind, SCSS or JSON**. Light and dark come in one file: it follows the visitor's OS setting via `prefers-color-scheme` and supports a manual `data-theme="dark"` toggle.
- **Checks accessibility**: in both modes, body text and links always reach WCAG AA (≥ 4.5:1) and buttons stand out from the page (≥ 3:1). When a Wada color is too mid-tone for text or a background, the skill uses a tint or shade of that color and says which roles it changed, so you know what comes straight from the book.

```css
/* python3 scripts/wada.py tokens 1 */
:root {
  --wada-english-red: #d96629;
  --wada-cerulian-blue: #0093a5;
  color-scheme: light dark;
  --color-background: #fff3ea; /* derived tint of English Red */
  --color-text: #1e5a64;       /* derived shade of Cerulian Blue */
  --color-primary: #d96629;    /* English Red */
  ...
}
@media (prefers-color-scheme: dark) { :root:not([data-theme="light"]) { ... } }
:root[data-theme="dark"] { ... }
```

## Install

**Claude Code (plugin marketplace)**
```
/plugin marketplace add theMajesticUser/wada-color-palettes
/plugin install wada-color-palettes@wada-color-palettes
```

**Any agent that supports Agent Skills (skills CLI)**
```
npx skills add theMajesticUser/wada-color-palettes
```

**Manual**: copy `skills/wada-color-palettes/` into `~/.claude/skills/` (personal) or `.claude/skills/` (per project).

## Use the script directly

You only need Python 3.8+. There are no dependencies.

```bash
cd skills/wada-color-palettes
python3 scripts/wada.py suggest "cozy coffee shop"     # 3 options, light + dark, with preview page
python3 scripts/wada.py tags                          # mood tags + counts
python3 scripts/wada.py list --tags earthy,soft       # filter palettes
python3 scripts/wada.py search "#2a6f97"              # nearest Wada colors to a hex
python3 scripts/wada.py preview 12 87 250 -o preview.html
python3 scripts/wada.py tokens 87 --format tailwind   # light + dark tokens
python3 scripts/wada.py gallery -o gallery.html       # all 348 with filters
```

## Layout

```
skills/wada-color-palettes/
├── SKILL.md                 # instructions the agent follows
├── scripts/wada.py          # suggest, search, preview, gallery, tokens (stdlib only)
├── data/colors.json         # the dataset (159 colors, 348 combinations)
└── references/              # tag definitions, web usage guide, full catalog
docs/index.html              # gallery of all palettes (GitHub Pages)
```

## Credits

- **Colors and combinations:** Sanzo Wada (1883–1967), *A Dictionary of Color Combinations* (*配色事典*), originally published 1933–34. The modern edition is from Seigensha Art.
- **Dataset:** [mattdesl/dictionary-of-colour-combinations](https://github.com/mattdesl/dictionary-of-colour-combinations) (MIT, © Matt DesLauriers), based on the original work of [dblodorn/sanzo-wada](https://github.com/dblodorn/sanzo-wada).
- **Skill, tooling and accessibility mapping:** Azeem Parvez ([@theMajesticUser](https://github.com/theMajesticUser)).

The color values come from CMYK print data converted to RGB, so they are close to the book but won't match it exactly. If you love these palettes, buy the book.

## License

MIT. See [LICENSE](LICENSE).
