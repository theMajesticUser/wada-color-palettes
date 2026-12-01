#!/usr/bin/env python3
"""
wada.py - browse Sanzo Wada's "A Dictionary of Color Combinations" (348 palettes,
159 colors) and turn any palette into ready-to-use website design tokens.

Standard library only. Python 3.8+.

Subcommands
  list     [--tags warm,pastel] [--size 2|3|4] [--limit N] [--json]
  show     ID [ID ...] [--json]
  search   TEXT            color-name search, or a hex (#aabbcc) for nearest colors
  random   [--tags ...] [--size N] [--count N] [--seed N]
  tags                     list available mood tags with counts
  tokens   ID [--mode both|light|dark] [--format css|scss|tailwind|json]   (default: both)
  preview  ID [ID ...] [-o out.html] [--mode both|light|dark]               (default: both)

Data: colors.json from github.com/mattdesl/dictionary-of-colour-combinations (MIT).
"""
import argparse
import html
import json
import math
import os
import random as _random
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
DATA = os.path.join(HERE, "..", "data", "colors.json")

# ----------------------------------------------------------------------------
# Color math (sRGB <-> CIELAB D65, WCAG contrast)
# ----------------------------------------------------------------------------

def hex_to_rgb(h):
    h = h.strip().lstrip("#")
    if len(h) == 3:
        h = "".join(c * 2 for c in h)
    if len(h) != 6:
        raise ValueError("bad hex: %r" % h)
    return tuple(int(h[i:i + 2], 16) for i in (0, 2, 4))


def rgb_to_hex(rgb):
    return "#%02x%02x%02x" % tuple(max(0, min(255, int(round(c)))) for c in rgb)


def _lin(c):
    c /= 255.0
    return c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4


def _unlin(c):
    c = max(0.0, min(1.0, c))
    return 255.0 * (12.92 * c if c <= 0.0031308 else 1.055 * c ** (1 / 2.4) - 0.055)


def rel_luminance(rgb):
    r, g, b = (_lin(c) for c in rgb)
    return 0.2126 * r + 0.7152 * g + 0.0722 * b


def contrast(a, b):
    la, lb = rel_luminance(a), rel_luminance(b)
    hi, lo = max(la, lb), min(la, lb)
    return (hi + 0.05) / (lo + 0.05)


_XN, _YN, _ZN = 0.95047, 1.0, 1.08883


def rgb_to_lab(rgb):
    r, g, b = (_lin(c) for c in rgb)
    x = (0.4124 * r + 0.3576 * g + 0.1805 * b) / _XN
    y = (0.2126 * r + 0.7152 * g + 0.0722 * b) / _YN
    z = (0.0193 * r + 0.1192 * g + 0.9505 * b) / _ZN

    def f(t):
        return t ** (1 / 3) if t > 216 / 24389 else (24389 / 27 * t + 16) / 116

    fx, fy, fz = f(x), f(y), f(z)
    return (116 * fy - 16, 500 * (fx - fy), 200 * (fy - fz))


def lab_to_rgb(lab):
    L, a, b = lab
    fy = (L + 16) / 116
    fx = fy + a / 500
    fz = fy - b / 200

    def finv(t):
        return t ** 3 if t ** 3 > 216 / 24389 else (116 * t - 16) / (24389 / 27)

    x, y, z = finv(fx) * _XN, finv(fy) * _YN, finv(fz) * _ZN
    r = 3.2406 * x - 1.5372 * y - 0.4986 * z
    g = -0.9689 * x + 1.8758 * y + 0.0415 * z
    bl = 0.0557 * x - 0.2040 * y + 1.0570 * z
    return tuple(_unlin(c) for c in (r, g, bl))


def lch(lab):
    L, a, b = lab
    return L, math.hypot(a, b), (math.degrees(math.atan2(b, a)) + 360) % 360


def delta_e(l1, l2):
    return math.sqrt(sum((p - q) ** 2 for p, q in zip(l1, l2)))


def shade_to_contrast(rgb, against, target, toward="dark"):
    """Move a color's Lab lightness (keeping its hue/some chroma) until it reaches
    `target` contrast against `against`. Returns (rgb, achieved_contrast)."""
    L, a, b = rgb_to_lab(rgb)
    best = rgb
    steps = range(int(L), -1, -1) if toward == "dark" else range(int(L), 101)
    for Lx in steps:
        # bleed off chroma as we approach the extremes so text stays neutral-ish
        k = 0.6 if toward == "dark" else 0.35
        cand = lab_to_rgb((Lx, a * k, b * k))
        best = cand
        if contrast(cand, against) >= target:
            return cand, contrast(cand, against)
    return best, contrast(best, against)


# ----------------------------------------------------------------------------
# Dataset
# ----------------------------------------------------------------------------

SWATCH_NAMES = {0: "I", 1: "II", 2: "III", 3: "IV", 4: "V", 5: "VI"}


def load():
    with open(DATA, encoding="utf-8") as fh:
        colors = json.load(fh)
    for i, c in enumerate(colors):
        c["index"] = i
        c["rgb"] = tuple(c["rgb"])
        c["lab_calc"] = rgb_to_lab(c["rgb"])
        c["L"], c["C"], c["H"] = lch(c["lab_calc"])
    palettes = {}
    for c in colors:
        for pid in c["combinations"]:
            palettes.setdefault(pid, []).append(c)
    out = {}
    for pid in sorted(palettes):
        cols = palettes[pid]
        out[pid] = {"id": pid, "colors": cols, "tags": tag_palette(cols)}
    return colors, out


def _is_warm(h):
    return h < 75 or h >= 330


def _is_cool(h):
    return 150 <= h < 300


def tag_palette(cols):
    """Heuristic mood tags computed from Lab/LCh values. Intentionally simple and
    explainable: see references/tags.md for the definitions."""
    Ls = [c["L"] for c in cols]
    Cs = [c["C"] for c in cols]
    chromatic = [c for c in cols if c["C"] >= 12]
    tags = set()
    meanL, meanC = sum(Ls) / len(Ls), sum(Cs) / len(Cs)
    spanL = max(Ls) - min(Ls)

    if meanL >= 72 and max(Cs) <= 45:
        tags.add("pastel")
    if meanL >= 70:
        tags.add("light")
    if meanL <= 45:
        tags.add("dark")
    if meanC >= 50 or max(Cs) >= 80:
        tags.add("vibrant")
    if meanC <= 22:
        tags.add("muted")
    if spanL >= 55:
        tags.add("high-contrast")
    if spanL <= 20:
        tags.add("low-contrast")

    if chromatic:
        warm = sum(_is_warm(c["H"]) for c in chromatic)
        cool = sum(_is_cool(c["H"]) for c in chromatic)
        if warm == len(chromatic):
            tags.add("warm")
        elif cool == len(chromatic):
            tags.add("cool")
        elif warm and cool:
            tags.add("warm-cool")
        hues = sorted(c["H"] for c in chromatic)
        if len(hues) >= 2:
            gaps = [(hues[(i + 1) % len(hues)] - hues[i]) % 360 for i in range(len(hues))]
            if 360 - max(gaps) <= 35:
                tags.add("analogous")
            if any(150 <= (h2 - h1) % 360 <= 210 for h1 in hues for h2 in hues):
                tags.add("complementary")
    else:
        tags.add("neutral")

    earthy = [c for c in chromatic if 20 <= c["H"] <= 100 and 25 <= c["L"] <= 70 and c["C"] <= 55]
    if chromatic and len(earthy) >= max(1, len(chromatic) - 1) and meanC < 45:
        tags.add("earthy")
    greens = [c for c in chromatic if 100 <= c["H"] <= 200]
    if greens and len(greens) >= len(cols) / 2:
        tags.add("natural")
    if any(c["L"] < 25 for c in cols) and any(c["L"] > 85 for c in cols):
        tags.add("bold")
    if meanL >= 55 and 15 <= meanC <= 40 and "vibrant" not in tags:
        tags.add("soft")
    pinkish = [c for c in chromatic if (c["H"] >= 330 or c["H"] < 20) and c["L"] > 60]
    if pinkish and "pastel" in tags:
        tags.add("romantic")
    return sorted(tags)


# ----------------------------------------------------------------------------
# Role assignment for websites
# ----------------------------------------------------------------------------

def _tint(rgb, L_target, chroma_keep):
    L, a, b = rgb_to_lab(rgb)
    return lab_to_rgb((L_target, a * chroma_keep, b * chroma_keep))


def assign_roles(pal, mode="light"):
    """Map a 2-4 color palette onto web UI roles, guaranteeing WCAG AA (4.5:1)
    for body text and links.

    Wada's colors are mostly mid-tones, which make tiring page backgrounds. So a
    palette color only becomes the page background when it is already light
    (L* >= 88) or dark (L* <= 20) enough; otherwise the background is a quiet
    tint of the palette's lightest/darkest color and every palette color is
    free to act as primary / accent / surface. Anything derived is labelled
    with its source so the user always knows what came from the book."""
    cols = pal["colors"]
    light = mode == "light"
    by_L = sorted(cols, key=lambda c: c["L"], reverse=light)  # most bg-like first
    notes = []
    anchor = by_L[0]

    if (light and anchor["L"] >= 88) or (not light and anchor["L"] <= 20):
        bg, bg_src = anchor["rgb"], anchor["name"]
        rest = [c for c in cols if c is not anchor]
    else:
        bg = _tint(anchor["rgb"], 97 if light else 11, 0.12 if light else 0.25)
        bg_src = "derived tint of %s" % anchor["name"]
        rest = list(cols)

    def readable(target):
        """Best text color: a palette color if one passes `target`, else a shade
        of the most extreme palette color, else plain near-black/white."""
        ok = [c for c in rest if contrast(c["rgb"], bg) >= target]
        if ok:
            c = max(ok, key=lambda c: c["C"] * 0.3 + contrast(c["rgb"], bg))
            return c["rgb"], c["name"]
        base = by_L[-1]
        rgb, got = shade_to_contrast(base["rgb"], bg, 7.0 if target >= 4.5 else target,
                                     "dark" if light else "light")
        if got >= target:
            return rgb, "derived shade of %s" % base["name"]
        return ((20, 20, 20) if light else (245, 245, 240)), "neutral fallback"

    # text prefers a quiet, very legible color: aim for 7:1
    text, text_src = readable(7.0)
    if text_src.startswith("derived") or text_src == "neutral fallback":
        notes.append("body text is %s (no palette color reaches 7:1 on the background)" % text_src)

    chromatic = sorted(rest, key=lambda c: c["C"], reverse=True)
    primary_c = chromatic[0]
    primary = primary_c["rgb"]
    on_primary = max([(255, 255, 255), (17, 17, 17), text, bg], key=lambda x: contrast(x, primary))

    link, link_src = primary, primary_c["name"]
    if contrast(primary, bg) < 4.5:
        link, got = shade_to_contrast(primary, bg, 4.5, "dark" if light else "light")
        link_src = "derived shade of %s" % primary_c["name"]
        if got < 4.5:
            link, link_src = text, text_src
        notes.append("link color is %s so it passes 4.5:1 (raw %s is %.2f:1)"
                     % (link_src, primary_c["name"], contrast(primary, bg)))

    accent_c = chromatic[1] if len(chromatic) > 1 else primary_c
    # surface: a palette color near the background lightness, else a slightly
    # deeper tint of the anchor
    near = [c for c in rest if c is not primary_c and abs(c["L"] - rgb_to_lab(bg)[0]) <= 14]
    if near:
        surface, surface_src = near[0]["rgb"], near[0]["name"]
    else:
        surface = _tint(anchor["rgb"], 92 if light else 17, 0.3 if light else 0.35)
        surface_src = "derived tint of %s" % anchor["name"]

    roles = {
        "background": (bg, bg_src),
        "surface": (surface, surface_src),
        "text": (text, text_src),
        "primary": (primary, primary_c["name"]),
        "on-primary": (on_primary, "chosen for contrast"),
        "link": (link, link_src),
        "accent": (accent_c["rgb"], accent_c["name"]),
    }
    checks = {
        "text/background": contrast(text, bg),
        "text/surface": contrast(text, surface),
        "on-primary/primary": contrast(on_primary, primary),
        "link/background": contrast(link, bg),
        "accent/background": contrast(accent_c["rgb"], bg),
    }
    if checks["text/surface"] < 4.5:
        notes.append("text on surface is only %.2f:1 - keep long text off the surface color" % checks["text/surface"])
    if checks["on-primary/primary"] < 4.5:
        notes.append("button label on primary is %.2f:1 - fine for large/bold text (>=3:1) only" % checks["on-primary/primary"])
    if checks["accent/background"] < 3:
        notes.append("accent is %.2f:1 on background - decorative use only (borders, fills, illustrations)" % checks["accent/background"])
    return roles, checks, notes


# ----------------------------------------------------------------------------
# Output helpers
# ----------------------------------------------------------------------------

def fmt_palette(p):
    names = ", ".join("%s %s" % (c["name"], c["hex"]) for c in p["colors"])
    return "#%03d  [%s]  %s" % (p["id"], " ".join(p["tags"]), names)


def palette_json(p):
    return {
        "id": p["id"],
        "tags": p["tags"],
        "colors": [{"name": c["name"], "hex": c["hex"], "rgb": list(c["rgb"]),
                    "cmyk": c["cmyk"], "swatch_group": SWATCH_NAMES[c["swatch"]]}
                   for c in p["colors"]],
    }


def filter_palettes(pals, tags=None, size=None):
    res = list(pals.values())
    if tags:
        want = [t.strip() for t in tags.split(",") if t.strip()]
        res = [p for p in res if all(t in p["tags"] for t in want)]
    if size:
        res = [p for p in res if len(p["colors"]) == size]
    return res


def slug(s):
    return "".join(ch if ch.isalnum() else "-" for ch in s.lower()).strip("-")


def _theme(p, mode):
    roles, checks, notes = assign_roles(p, mode)
    return {k: rgb_to_hex(v[0]) for k, v in roles.items()}, roles, checks, notes


def _checks_line(mode, checks, notes, c="/*", e="*/"):
    out = ["%s %s contrast: %s %s" % (c, mode, ", ".join("%s %.2f:1" % kv for kv in checks.items()), e)]
    out += ["%s %s note: %s %s" % (c, mode, n, e) for n in notes]
    return [l.rstrip() for l in out]


def render_tokens(p, mode, fmt):
    """mode: 'both' (default - light + dark in one file), 'light' or 'dark'."""
    modes = ["light", "dark"] if mode == "both" else [mode]
    themes = {m: _theme(p, m) for m in modes}
    raw = [(slug(c["name"]), c["hex"]) for c in p["colors"]]
    header = ("Wada palette #%d - %s - from A Dictionary of Color Combinations, Sanzo Wada (1933)"
              % (p["id"], " + ".join(modes)))

    if fmt == "json":
        return json.dumps({
            "palette": palette_json(p),
            "themes": {m: {"roles": {k: {"hex": h[k], "source": r[k][1]} for k in h},
                           "contrast": {k: round(v, 2) for k, v in c.items()},
                           "notes": n} for m, (h, r, c, n) in themes.items()},
        }, indent=2)

    if fmt == "scss":
        lines = ["// %s" % header]
        lines += ["$wada-%s: %s;" % (n, h) for n, h in raw]
        for m, (h, r, c, n) in themes.items():
            lines += ["", "$theme-%s: (" % m]
            lines += ['  "%s": %s,' % (k, v) for k, v in h.items()]
            lines += [");"]
            lines += _checks_line(m, c, n, "//", "")
        return "\n".join(lines)

    # css and tailwind both use CSS custom properties so one stylesheet carries
    # both themes: OS preference by default, overridable with data-theme.
    first = modes[0]
    h0, r0, c0, n0 = themes[first]
    css = ["/* %s */" % header, ":root {"]
    css += ["  --wada-%s: %s;" % (n, h) for n, h in raw]
    css += [""]
    if len(modes) == 2:
        css += ["  color-scheme: light dark;"]
    css += ["  --color-%s: %s; /* %s */" % (k, h0[k], r0[k][1]) for k in h0]
    css += ["}"]
    if len(modes) == 2:
        hd, rd, cd, nd = themes["dark"]
        dark_vars = ["  --color-%s: %s; /* %s */" % (k, hd[k], rd[k][1]) for k in hd]
        css += ["", "/* dark: follows the OS setting unless the page forces light */",
                "@media (prefers-color-scheme: dark) {", '  :root:not([data-theme="light"]) {']
        css += ["  " + v for v in dark_vars]
        css += ["  }", "}", "", "/* manual toggle: <html data-theme=\"dark\"> */", ':root[data-theme="dark"] {']
        css += dark_vars
        css += ["}", ':root[data-theme="light"] { color-scheme: light; }',
                ':root[data-theme="dark"]  { color-scheme: dark; }']
    css += [""]
    for m, (h, r, c, n) in themes.items():
        css += _checks_line(m, c, n)

    if fmt == "tailwind":
        tw = ["", "/* tailwind.config.js -> theme.extend.colors (values swap automatically per theme)",
              "   with darkMode: ['selector', '[data-theme=\"dark\"]'] if you also use dark: variants",
              "colors: {"]
        tw += ['  "%s": "var(--color-%s)",' % (k, k) for k in h0]
        tw += ["  wada: {"] + ['    "%s": "var(--wada-%s)",' % (n, n) for n, _ in raw] + ["  },", "}", "*/"]
        return "\n".join(css + tw)
    return "\n".join(css)


PREVIEW_CSS = """
*{box-sizing:border-box}body{margin:0;font:16px/1.5 system-ui,-apple-system,Segoe UI,Roboto,sans-serif;background:#f4f4f2;color:#222}
header.top{padding:24px 32px}header.top h1{margin:0 0 4px;font-size:22px}header.top p{margin:0;color:#666}
.grid{display:grid;grid-template-columns:repeat(auto-fill,minmax(420px,1fr));gap:24px;padding:0 32px 48px}
.card{border-radius:14px;overflow:hidden;box-shadow:0 1px 3px rgba(0,0,0,.12);background:#fff}
.strip{display:flex;height:84px}.strip div{flex:1;display:flex;align-items:flex-end;padding:6px 8px;font:11px/1.2 ui-monospace,monospace}
.meta{padding:10px 14px;font-size:13px;color:#444;border-bottom:1px solid #eee}.meta b{color:#111}
.tag{display:inline-block;background:#eee;border-radius:99px;padding:1px 8px;margin:2px 2px 0 0;font-size:11px}
.site{padding:22px}.site nav{display:flex;justify-content:space-between;align-items:center;margin-bottom:18px;font-weight:600}
.site nav span{font-weight:400;font-size:14px;margin-left:14px}.site h2{margin:0 0 8px;font-size:26px;line-height:1.15}
.site p{margin:0 0 14px}.btn{display:inline-block;padding:9px 16px;border-radius:8px;font-weight:600;font-size:14px;margin-right:8px}
.panel{margin-top:16px;padding:14px;border-radius:10px;font-size:14px}.chk{padding:8px 14px 12px;font:11px/1.5 ui-monospace,monospace;color:#555}
"""


def render_preview(items):
    """items: list of (palette, mode) pairs."""
    cards = []
    for p, mode in items:
        roles, checks, notes = assign_roles(p, mode)
        h = {k: rgb_to_hex(v[0]) for k, v in roles.items()}
        strip = "".join(
            '<div style="background:%s;color:%s">%s<br>%s</div>' % (
                c["hex"], "#fff" if c["L"] < 55 else "#111", html.escape(c["name"]), c["hex"])
            for c in p["colors"])
        tags = "".join('<span class="tag">%s</span>' % t for t in p["tags"])
        chk = " &middot; ".join("%s %.1f" % (k, v) for k, v in checks.items())
        nts = "".join("<div>&#9888; %s</div>" % html.escape(n) for n in notes)
        cards.append(f"""
<div class="card"><div class="strip">{strip}</div>
<div class="meta"><b>#{p['id']}</b> &middot; {len(p['colors'])} colors &middot; {mode} {tags}</div>
<div class="site" style="background:{h['background']};color:{h['text']}">
 <nav><div>Studio&nbsp;Wada</div><div><span style="color:{h['link']}">Work</span><span style="color:{h['link']}">About</span><span style="color:{h['link']}">Contact</span></div></nav>
 <h2>Quiet colors, <span style="color:{h['primary']}">loud ideas.</span></h2>
 <p>Body copy set in the text color on the page background, with an <a style="color:{h['link']}" href="#">inline link</a>.</p>
 <span class="btn" style="background:{h['primary']};color:{h['on-primary']}">Get started</span>
 <span class="btn" style="border:2px solid {h['accent']};color:{h['text']}">Learn more</span>
 <div class="panel" style="background:{h['surface']};border-left:4px solid {h['accent']}">A surface panel for cards, sidebars and callouts.</div>
</div><div class="chk">contrast: {chk}{nts}</div></div>""")
    return f"""<!doctype html><html><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>Wada palettes preview</title><style>{PREVIEW_CSS}</style></head><body>
<header class="top"><h1>Wada palette preview</h1><p>From <i>A Dictionary of Color Combinations</i> by Sanzo Wada (1933). Data: mattdesl/dictionary-of-colour-combinations (MIT).</p></header>
<div class="grid">{''.join(cards)}</div></body></html>"""


# ----------------------------------------------------------------------------
# CLI
# ----------------------------------------------------------------------------

def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sp = ap.add_subparsers(dest="cmd", required=True)

    a = sp.add_parser("list"); a.add_argument("--tags"); a.add_argument("--size", type=int)
    a.add_argument("--limit", type=int, default=0); a.add_argument("--json", action="store_true")
    a = sp.add_parser("show"); a.add_argument("ids", type=int, nargs="+"); a.add_argument("--json", action="store_true")
    a = sp.add_parser("search"); a.add_argument("text"); a.add_argument("--limit", type=int, default=8)
    a = sp.add_parser("random"); a.add_argument("--tags"); a.add_argument("--size", type=int)
    a.add_argument("--count", type=int, default=5); a.add_argument("--seed", type=int)
    sp.add_parser("tags")
    a = sp.add_parser("tokens"); a.add_argument("id", type=int)
    a.add_argument("--mode", choices=["both", "light", "dark"], default="both")
    a.add_argument("--format", choices=["css", "scss", "tailwind", "json"], default="css")
    a = sp.add_parser("preview"); a.add_argument("ids", type=int, nargs="+")
    a.add_argument("-o", "--out", default="wada-preview.html")
    a.add_argument("--mode", choices=["both", "light", "dark"], default="both")

    args = ap.parse_args(argv)
    colors, pals = load()

    def get(pid):
        if pid not in pals:
            sys.exit("palette %d does not exist (valid: 1-348)" % pid)
        return pals[pid]

    if args.cmd == "list":
        res = filter_palettes(pals, args.tags, args.size)
        if args.limit:
            res = res[:args.limit]
        if args.json:
            print(json.dumps([palette_json(p) for p in res], indent=2))
        else:
            print("%d palettes" % len(res))
            for p in res:
                print(fmt_palette(p))
    elif args.cmd == "show":
        res = [get(i) for i in args.ids]
        if args.json:
            print(json.dumps([palette_json(p) for p in res], indent=2))
        else:
            for p in res:
                print(fmt_palette(p))
    elif args.cmd == "tags":
        counts = {}
        for p in pals.values():
            for t in p["tags"]:
                counts[t] = counts.get(t, 0) + 1
        for t, n in sorted(counts.items(), key=lambda kv: -kv[1]):
            print("%-15s %d" % (t, n))
    elif args.cmd == "random":
        res = filter_palettes(pals, args.tags, args.size)
        rng = _random.Random(args.seed)
        for p in rng.sample(res, min(args.count, len(res))):
            print(fmt_palette(p))
    elif args.cmd == "search":
        q = args.text.strip()
        is_hex = q.startswith("#") or (len(q) in (3, 6) and all(ch in "0123456789abcdefABCDEF" for ch in q))
        if is_hex:
            target = rgb_to_lab(hex_to_rgb(q))
            ranked = sorted(colors, key=lambda c: delta_e(target, c["lab_calc"]))[:args.limit]
            print("Nearest Wada colors to %s (deltaE < 5 is a close match):" % q)
        else:
            ranked = [c for c in colors if q.lower() in c["name"].lower()][:args.limit]
            if not ranked:
                sys.exit("no color name contains %r - try a hex, or `tags`/`list --tags`" % q)
        for c in ranked:
            extra = "  dE=%.1f" % delta_e(target, c["lab_calc"]) if is_hex else ""
            print("%-22s %s%s  palettes: %s" % (c["name"], c["hex"], extra, ", ".join(map(str, c["combinations"]))))
    elif args.cmd == "tokens":
        print(render_tokens(get(args.id), args.mode, args.format))
    elif args.cmd == "preview":
        res = [get(i) for i in args.ids]
        modes = ["light", "dark"] if args.mode == "both" else [args.mode]
        out_html = render_preview([(p, m) for p in res for m in modes])
        with open(args.out, "w", encoding="utf-8") as fh:
            fh.write(out_html)
        print("wrote %s (%d palette%s, %s)" % (os.path.abspath(args.out), len(res), "" if len(res) == 1 else "s", args.mode))


if __name__ == "__main__":
    main()
