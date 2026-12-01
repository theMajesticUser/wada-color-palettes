# Using the tokens on a real site

`wada.py tokens <id>` emits role variables that swap between light and dark
automatically. Build components on the roles, never on raw `--wada-*` colors, so
both themes keep working.

## Base styles
```css
html { background: var(--color-background); color: var(--color-text); }
a { color: var(--color-link); }
.card { background: var(--color-surface); border-radius: 12px; padding: 1.25rem; }
.btn-primary { background: var(--color-primary); color: var(--color-on-primary); }
.btn-primary:hover { filter: brightness(1.08); }
.btn-ghost { border: 2px solid var(--color-accent); color: var(--color-text); background: transparent; }
:focus-visible { outline: 3px solid var(--color-link); outline-offset: 2px; }
hr, .divider { border-color: color-mix(in srgb, var(--color-text) 15%, transparent); }
```
`color-mix()` is widely supported in modern browsers and is handy for hover states,
borders and muted text (`color-mix(in srgb, var(--color-text) 70%, var(--color-background))`)
— check muted text still reaches 4.5:1.

## Theme toggle (optional)
The CSS follows the OS by default. To let visitors choose:
```html
<button id="theme-toggle" aria-label="Toggle dark mode">◐</button>
<script>
  const root = document.documentElement;
  const saved = localStorage.getItem('theme');
  if (saved) root.dataset.theme = saved;
  document.getElementById('theme-toggle').onclick = () => {
    const dark = root.dataset.theme
      ? root.dataset.theme === 'dark'
      : matchMedia('(prefers-color-scheme: dark)').matches;
    root.dataset.theme = dark ? 'light' : 'dark';
    localStorage.setItem('theme', root.dataset.theme);
  };
</script>
```
Put the `saved` lines in `<head>` to avoid a flash of the wrong theme.

## Tailwind
Paste the CSS block into your global stylesheet, then use the mapping from the
comment in `--format tailwind` output in `theme.extend.colors`. Classes like
`bg-background text-text bg-primary text-on-primary` then switch themes on their own,
so you rarely need `dark:` variants. If you do, set
`darkMode: ['selector', '[data-theme="dark"]']` (Tailwind v3.4+) — in Tailwind v4 use
`@custom-variant dark (&:where([data-theme=dark], [data-theme=dark] *));`
and put the variables in `@theme` / `:root` instead of a config file.

## Contrast rules of thumb (WCAG 2.x)
- Body text and links: ≥ 4.5:1. The script guarantees this for `text` and `link`.
- Large text (≥ 24px, or ≥ 18.66px bold) and UI parts like icons, input borders: ≥ 3:1.
- `accent` under 3:1 against the background is decoration only: fills, illustration,
  thick borders next to text that carries the meaning.
- Don't put long text on `surface` if the note says text/surface is under 4.5:1.

## Charts and illustrations
For data viz, use the raw `--wada-*` colors as the categorical series (2–4 of them),
in the palette's order, and keep labels in `--color-text`.
