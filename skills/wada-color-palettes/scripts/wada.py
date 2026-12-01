#!/usr/bin/env python3
"""
wada.py - browse Sanzo Wada's "A Dictionary of Color Combinations" (348 palettes,
159 colors) and turn any palette into ready-to-use website design tokens.

Standard library only. Python 3.8+.

Subcommands
  suggest  "cozy coffee shop, dark mode" [--count 3] [--page 2] [--json]   <- start here
  list     [--tags warm,pastel] [--size 2|3|4] [--limit N] [--json]
  show     ID [ID ...] [--json]
  search   TEXT            color-name search, or a hex (#aabbcc) for nearest colors
  random   [--tags ...] [--size N] [--count N] [--seed N]
  tags                     list available mood tags with counts
  tokens   ID [--mode both|light|dark] [--format css|scss|tailwind|json]   (default: both)
  preview  ID [ID ...] [-o out.html] [--mode both|light|dark]               (default: both)
  gallery  [-o out.html]   all 348 palettes with mood filters + light/dark toggle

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

    earthy = [c for c in chromatic if 30 <= c["H"] <= 100 and 20 <= c["L"] <= 64 and c["C"] <= 50]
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

    # primary must stand out from the page (>= 3:1, the WCAG UI-component bar);
    # prefer the most colorful palette color that does, else shade one until it does
    chromatic = sorted(rest, key=lambda c: c["C"], reverse=True)
    visible = [c for c in chromatic if contrast(c["rgb"], bg) >= 3.0]
    if visible:
        primary_c = visible[0]
        primary, primary_src = primary_c["rgb"], primary_c["name"]
    else:
        primary_c = chromatic[0]
        primary, _ = shade_to_contrast(primary_c["rgb"], bg, 3.0, "dark" if light else "light")
        primary_src = "derived shade of %s" % primary_c["name"]
        notes.append("primary is %s so buttons stand out (>= 3:1)" % primary_src)
    chromatic = [primary_c] + [c for c in chromatic if c is not primary_c]
    on_primary = max([(255, 255, 255), (17, 17, 17), text, bg], key=lambda x: contrast(x, primary))

    link, link_src = primary, primary_src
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
        "primary": (primary, primary_src),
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


# ----------------------------------------------------------------------------
# Suggestions: plain-language brief -> a few distinct, ranked palettes
# ----------------------------------------------------------------------------

# keyword -> {tag: weight}. Matched as whole words or phrases in the brief.
MOODS = {
    # food & hospitality
    "coffee": {"earthy": 3, "warm": 2}, "cafe": {"warm": 2, "earthy": 2, "soft": 1},
    "bakery": {"warm": 2, "soft": 2, "pastel": 1, "light": 1}, "restaurant": {"warm": 2, "earthy": 1, "bold": 1},
    "food": {"warm": 2, "vibrant": 1}, "wine": {"dark": 2, "warm": 2, "muted": 1}, "bar": {"dark": 2, "bold": 1},
    "hotel": {"soft": 2, "muted": 1, "earthy": 1}, "tea": {"natural": 2, "soft": 2, "earthy": 1},
    # wellness & nature
    "wellness": {"soft": 3, "natural": 2, "pastel": 1}, "spa": {"soft": 3, "pastel": 2, "low-contrast": 1},
    "yoga": {"soft": 3, "natural": 2, "earthy": 1}, "calm": {"soft": 3, "cool": 2, "analogous": 1, "low-contrast": 1},
    "health": {"cool": 2, "soft": 2, "natural": 1}, "medical": {"cool": 3, "light": 2, "soft": 1},
    "therapy": {"soft": 3, "pastel": 1, "natural": 1}, "eco": {"natural": 3, "earthy": 2},
    "nature": {"natural": 3, "earthy": 2}, "garden": {"natural": 3, "warm-cool": 1, "soft": 1},
    "outdoor": {"natural": 2, "earthy": 2, "bold": 1}, "organic": {"earthy": 3, "natural": 2, "soft": 1},
    "ocean": {"cool": 3, "light": 1}, "travel": {"warm-cool": 2, "vibrant": 1, "complementary": 1},
    # business & tech
    "tech": {"cool": 2, "high-contrast": 2, "vibrant": 1}, "saas": {"cool": 2, "high-contrast": 1, "light": 1},
    "startup": {"vibrant": 2, "complementary": 1, "high-contrast": 1}, "fintech": {"cool": 3, "dark": 1, "high-contrast": 1},
    "finance": {"cool": 2, "muted": 2, "dark": 1}, "law": {"muted": 3, "dark": 2}, "corporate": {"cool": 2, "muted": 2},
    "consulting": {"muted": 2, "cool": 1, "high-contrast": 1}, "dashboard": {"cool": 2, "muted": 1, "complementary": 1},
    "professional": {"muted": 2, "cool": 1, "high-contrast": 1}, "trust": {"cool": 3, "muted": 1},
    "ai": {"cool": 2, "vibrant": 1, "dark": 1}, "crypto": {"dark": 2, "vibrant": 2}, "gaming": {"vibrant": 3, "dark": 2, "bold": 1},
    # creative & style
    "portfolio": {"muted": 2, "high-contrast": 1, "bold": 1}, "photography": {"muted": 3, "dark": 1},
    "architecture": {"muted": 3, "low-contrast": 1}, "minimal": {"muted": 3, "light": 1, "analogous": 1},
    "minimalist": {"muted": 3, "light": 1}, "editorial": {"high-contrast": 2, "muted": 1, "bold": 1},
    "magazine": {"bold": 2, "high-contrast": 2}, "blog": {"soft": 1, "light": 1, "high-contrast": 1},
    "art": {"vibrant": 2, "complementary": 2}, "gallery": {"muted": 2, "high-contrast": 1},
    "music": {"vibrant": 2, "dark": 2, "bold": 1}, "festival": {"vibrant": 3, "warm-cool": 2},
    "fashion": {"high-contrast": 2, "bold": 2, "muted": 1}, "luxury": {"dark": 3, "muted": 2, "high-contrast": 1},
    "premium": {"dark": 2, "muted": 2}, "elegant": {"muted": 2, "dark": 1, "soft": 1},
    "vintage": {"earthy": 2, "muted": 2, "warm": 1}, "retro": {"warm": 2, "earthy": 1, "complementary": 1},
    "japanese": {"muted": 2, "soft": 1, "earthy": 1}, "zen": {"muted": 2, "soft": 2, "natural": 1, "low-contrast": 1},
    "craft": {"earthy": 3, "warm": 1}, "handmade": {"earthy": 3, "soft": 1}, "pottery": {"earthy": 3, "warm": 1, "soft": 1},
    # people & feelings
    "kids": {"vibrant": 3, "warm-cool": 2, "complementary": 1}, "children": {"vibrant": 3, "warm-cool": 2},
    "school": {"vibrant": 2, "warm-cool": 1}, "education": {"warm-cool": 2, "soft": 1, "high-contrast": 1},
    "baby": {"pastel": 3, "soft": 2, "light": 1}, "wedding": {"romantic": 3, "pastel": 2, "soft": 1},
    "beauty": {"romantic": 2, "soft": 2, "pastel": 1}, "cosmetics": {"romantic": 2, "soft": 2},
    "feminine": {"romantic": 3, "pastel": 1}, "playful": {"vibrant": 3, "warm-cool": 1, "complementary": 1},
    "fun": {"vibrant": 3, "warm-cool": 1}, "friendly": {"warm": 1, "soft": 2, "vibrant": 1},
    "cozy": {"warm": 3, "earthy": 2, "soft": 1}, "warm": {"warm": 3}, "cool": {"cool": 3}, "fresh": {"natural": 2, "light": 2, "cool": 1},
    "energetic": {"vibrant": 3, "bold": 1}, "bold": {"bold": 3, "vibrant": 1, "high-contrast": 1},
    "moody": {"dark": 3, "muted": 1}, "dark": {"dark": 3}, "light": {"light": 3}, "bright": {"vibrant": 2, "light": 2},
    "soft": {"soft": 3}, "muted": {"muted": 3}, "pastel": {"pastel": 3, "soft": 1}, "earthy": {"earthy": 3},
    "vibrant": {"vibrant": 3}, "colorful": {"vibrant": 2, "warm-cool": 2}, "serious": {"muted": 2, "dark": 1},
    "sport": {"vibrant": 2, "bold": 2, "high-contrast": 1}, "fitness": {"vibrant": 2, "bold": 2},
    "romantic": {"romantic": 3, "pastel": 1}, "natural": {"natural": 3}, "simple": {"muted": 2, "analogous": 1},
    "harmonious": {"analogous": 3}, "contrast": {"high-contrast": 2, "complementary": 2},
}
SYNONYMS = {"coffeeshop": "coffee", "café": "cafe", "kid": "kids", "spas": "spa", "nonprofit": "trust",
            "ngo": "trust", "bank": "finance", "clinic": "medical", "dentist": "medical", "doctor": "medical",
            "software": "tech", "app": "tech", "developer": "tech", "restaurants": "restaurant", "brewery": "bar",
            "florist": "garden", "flowers": "garden", "plants": "garden", "jewelry": "luxury", "realestate": "corporate",
            "agency": "portfolio", "studio": "portfolio", "designer": "portfolio", "calming": "calm", "relaxing": "calm",
            "peaceful": "calm", "earth": "earthy", "warmth": "warm", "sporty": "sport", "gym": "fitness",
            "classy": "elegant", "sophisticated": "elegant", "chic": "fashion", "rustic": "earthy", "boho": "earthy",
            "colourful": "colorful", "neon": "vibrant", "pink": "romantic", "green": "natural", "blue": "cool"}

TAG_WORDS = {
    "warm": "warm", "cool": "cool", "warm-cool": "balanced warm + cool", "pastel": "pastel",
    "soft": "soft", "muted": "muted", "vibrant": "vibrant", "dark": "deep/moody", "light": "airy",
    "earthy": "earthy", "natural": "natural/green", "analogous": "harmonious (similar hues)",
    "complementary": "punchy (opposite hues)", "high-contrast": "strong contrast", "low-contrast": "gentle, low contrast",
    "bold": "bold", "romantic": "romantic", "neutral": "neutral",
}


# wanting the first tag makes palettes with the second one a worse fit
CONFLICTS = [("warm", "cool"), ("soft", "vibrant"), ("calm", "vibrant"), ("light", "dark"), ("pastel", "dark"),
             ("muted", "vibrant"), ("pastel", "bold"), ("soft", "bold"), ("earthy", "vibrant"), ("natural", "romantic"),
             ("dark", "pastel"), ("vibrant", "muted"), ("low-contrast", "high-contrast"), ("high-contrast", "low-contrast")]


def parse_brief(text):
    """Return ({tag: weight}, [matched keywords], [hex colors])."""
    import re
    low = text.lower()
    hexes = re.findall(r"#?\b([0-9a-f]{6}|[0-9a-f]{3})\b", low)
    hexes = [h for h in hexes if ("#" + h) in low]  # require the '#' to avoid matching words like 'cafe'
    words = re.findall(r"[a-zé]+", low)
    weights, hits = {}, []
    for w in words:
        w = SYNONYMS.get(w, w)
        if w in MOODS and w not in hits:
            hits.append(w)
            for t, v in MOODS[w].items():
                weights[t] = weights.get(t, 0) + v
    return weights, hits, ["#" + h for h in hexes]


def site_fit(p):
    """How well a palette works as a website theme (0..~3), independent of mood."""
    score = {2: 0.6, 3: 1.0, 4: 0.6}[len(p["colors"])]
    if max(c["C"] for c in p["colors"]) >= 30:
        score += 0.5  # has a color strong enough to be a button/primary
    for m in ("light", "dark"):
        roles, checks, notes = p["_roles"][m]
        score -= 0.12 * len(notes)
        if checks["accent/background"] >= 3:
            score += 0.25
    return score


def suggest(pals, colors, brief, count=3, page=1, size=None):
    weights, hits, hexes = parse_brief(brief)
    for p in pals.values():
        if "_roles" not in p:
            p["_roles"] = {m: assign_roles(p, m) for m in ("light", "dark")}
    targets = [rgb_to_lab(hex_to_rgb(h)) for h in hexes]
    scored = []
    for p in pals.values():
        if size and len(p["colors"]) != size:
            continue
        mood = sum(weights.get(t, 0) for t in p["tags"])
        for want, avoid in CONFLICTS:
            if weights.get(want, 0) >= 2 and avoid in p["tags"] and not weights.get(avoid):
                mood -= 0.6 * weights[want]
        brand, brand_note = 0.0, ""
        for tl, th in zip(targets, hexes):
            best = min(p["colors"], key=lambda c: delta_e(tl, c["lab_calc"]))
            d = delta_e(tl, best["lab_calc"])
            if d < 25:
                brand += 4 * (1 - d / 25)
                brand_note = "contains %s, close to your %s (dE %.0f)" % (best["name"], th, d)
        scored.append((mood * 1.0 + brand + site_fit(p), mood, brand_note, p))
    scored.sort(key=lambda x: (-x[0], x[3]["id"]))

    # greedy pick for variety: no shared colors, primaries visibly different
    chosen, need = [], count * page
    for sc in scored:
        p = sc[3]
        prim = p["_roles"]["light"][0]["primary"][0]
        ok = True
        for o in chosen:
            if set(c["name"] for c in p["colors"]) & set(c["name"] for c in o[3]["colors"]):
                ok = False; break
            if delta_e(rgb_to_lab(prim), rgb_to_lab(o[3]["_roles"]["light"][0]["primary"][0])) < 18:
                ok = False; break
        if ok:
            chosen.append(sc)
        if len(chosen) >= need:
            break
    chosen = chosen[count * (page - 1):]
    out = []
    for total, mood, brand_note, p in chosen:
        matched = [t for t in p["tags"] if weights.get(t)]
        why = []
        if matched:
            why.append("matches " + ", ".join(sorted(set(
                k for k in hits for t in matched if t in MOODS[k]))) + " -> " + ", ".join(TAG_WORDS[t] for t in matched))
        if brand_note:
            why.append(brand_note)
        if not why:
            why.append("a versatile, website-friendly combination")
        out.append({"palette": p, "score": total, "why": "; ".join(why),
                    "feel": ", ".join(TAG_WORDS[t] for t in p["tags"])})
    return out, hits, hexes


def suggestion_name(p):
    return " + ".join(c["name"] for c in p["colors"])


# ----------------------------------------------------------------------------
# HTML preview / gallery (light and dark side by side, filters, view toggle)
# ----------------------------------------------------------------------------

PREVIEW_CSS = """
*{box-sizing:border-box}body{margin:0;font:16px/1.5 system-ui,-apple-system,Segoe UI,Roboto,sans-serif;background:#f4f4f2;color:#222}
header.top{padding:24px 32px 8px}header.top h1{margin:0 0 4px;font-size:24px}header.top p{margin:0 0 6px;color:#555;max-width:900px}
.bar{position:sticky;top:0;z-index:5;background:#f4f4f2ee;backdrop-filter:blur(6px);padding:10px 32px;display:flex;flex-wrap:wrap;gap:6px;align-items:center;border-bottom:1px solid #e4e4e0}
.bar button{font:13px system-ui;border:1px solid #ccc;background:#fff;border-radius:99px;padding:4px 11px;cursor:pointer}
.bar button.on{background:#222;color:#fff;border-color:#222}.bar .sep{width:1px;height:22px;background:#ccc;margin:0 6px}
.bar input{font:13px system-ui;padding:5px 10px;border:1px solid #ccc;border-radius:99px;width:200px}.bar .count{font-size:13px;color:#666;margin-left:auto}
.grid{display:grid;grid-template-columns:repeat(auto-fill,minmax(620px,1fr));gap:24px;padding:20px 32px 48px}
.card{border-radius:14px;overflow:hidden;box-shadow:0 1px 3px rgba(0,0,0,.12);background:#fff}
.card.rec{outline:3px solid #222}
.strip{display:flex;height:72px}.strip div{flex:1;display:flex;align-items:flex-end;padding:6px 8px;font:11px/1.2 ui-monospace,monospace}
.meta{padding:10px 14px;font-size:13px;color:#444;border-bottom:1px solid #eee}.meta b{color:#111;font-size:15px}
.meta .why{margin-top:4px;color:#333}.badge{background:#222;color:#fff;border-radius:6px;padding:1px 7px;font-size:12px;margin-left:6px}
.tag{display:inline-block;background:#eee;border-radius:99px;padding:1px 8px;margin:2px 2px 0 0;font-size:11px}
.modes{display:grid;grid-template-columns:1fr 1fr}.only-light .modes,.only-dark .modes{grid-template-columns:1fr}
.only-light .site.dark,.only-light .chk .dark,.only-dark .site.light,.only-dark .chk .light{display:none}
.site{padding:18px;font-size:14px}.site .lbl{font:10px ui-monospace,monospace;opacity:.7;text-transform:uppercase;letter-spacing:.08em;margin-bottom:8px}
.site nav{display:flex;justify-content:space-between;align-items:center;margin-bottom:12px;font-weight:600}
.site nav span{font-weight:400;font-size:13px;margin-left:10px}.site h2{margin:0 0 6px;font-size:21px;line-height:1.15}
.site p{margin:0 0 12px}.btn{display:inline-block;padding:7px 13px;border-radius:8px;font-weight:600;font-size:13px;margin:0 6px 6px 0}
.panel{margin-top:8px;padding:10px 12px;border-radius:10px;font-size:13px}
.chk{display:grid;grid-template-columns:1fr 1fr;gap:12px;padding:8px 14px 12px;font:11px/1.5 ui-monospace,monospace;color:#555}
.only-light .chk,.only-dark .chk{grid-template-columns:1fr}
.hexes{font:11px ui-monospace,monospace;margin-top:4px}
@media (max-width:700px){.grid{grid-template-columns:1fr;padding:12px}.modes{grid-template-columns:1fr}}
"""

PREVIEW_JS = """
const st={tags:new Set(),q:''};const cards=[...document.querySelectorAll('.card')];
function apply(){let n=0;for(const c of cards){const t=c.dataset.tags.split(' ');const ok=[...st.tags].every(x=>t.includes(x))&&(!st.q||c.dataset.search.includes(st.q));c.style.display=ok?'':'none';if(ok)n++}
const el=document.getElementById('count');if(el)el.textContent=n+' palette'+(n==1?'':'s')}
document.querySelectorAll('[data-tag]').forEach(b=>b.onclick=()=>{const t=b.dataset.tag;st.tags.has(t)?st.tags.delete(t):st.tags.add(t);b.classList.toggle('on');apply()});
document.querySelectorAll('[data-view]').forEach(b=>b.onclick=()=>{document.querySelectorAll('[data-view]').forEach(x=>x.classList.remove('on'));b.classList.add('on');document.body.className=b.dataset.view==='both'?'':'only-'+b.dataset.view});
const q=document.getElementById('q');if(q)q.oninput=()=>{st.q=q.value.toLowerCase().trim();apply()};apply();
"""


def _mini_site(h, mode):
    return f"""<div class="site {mode}" style="background:{h['background']};color:{h['text']}">
 <div class="lbl">{mode} mode</div>
 <nav><div>Studio</div><div><span style="color:{h['link']}">Work</span><span style="color:{h['link']}">About</span><span style="color:{h['link']}">Contact</span></div></nav>
 <h2>Quiet colors, <span style="color:{h['primary']}">loud ideas.</span></h2>
 <p>Body text on the page background, with an <a style="color:{h['link']}" href="#">inline link</a>.</p>
 <span class="btn" style="background:{h['primary']};color:{h['on-primary']}">Get started</span><span class="btn" style="border:2px solid {h['accent']};color:{h['text']}">Learn more</span>
 <div class="panel" style="background:{h['surface']};border-left:4px solid {h['accent']}">A surface panel for cards and callouts.</div>
 <div class="hexes">bg {h['background']} · text {h['text']} · primary {h['primary']} · accent {h['accent']}</div>
</div>"""


def render_preview(pals_in, modes=("light", "dark"), title="Wada palette preview", intro="", extras=None, toolbar=True):
    """pals_in: list of palettes. extras: optional {palette_id: {"label","why","rec"}}."""
    extras = extras or {}
    cards, alltags = [], {}
    for p in pals_in:
        for t in p["tags"]:
            alltags[t] = alltags.get(t, 0) + 1
        ex = extras.get(p["id"], {})
        strip = "".join('<div style="background:%s;color:%s">%s<br>%s</div>' % (
            c["hex"], "#fff" if c["L"] < 55 else "#111", html.escape(c["name"]), c["hex"]) for c in p["colors"])
        tags = "".join('<span class="tag">%s</span>' % t for t in p["tags"])
        sites, chks = [], []
        for m in modes:
            roles, checks, notes = assign_roles(p, m)
            h = {k: rgb_to_hex(v[0]) for k, v in roles.items()}
            sites.append(_mini_site(h, m))
            chks.append('<div class="%s"><b>%s</b> text %.1f · link %.1f · button %.1f%s</div>' % (
                m, m, checks["text/background"], checks["link/background"], checks["on-primary/primary"],
                "".join("<br>&#9888; " + html.escape(n) for n in notes)))
        label = ex.get("label", "")
        head = (f'<b>{html.escape(label)}</b> · ' if label else "") + f'<b>#{p["id"]}</b>'
        if ex.get("rec"):
            head += '<span class="badge">recommended</span>'
        why = f'<div class="why">{html.escape(ex["why"])}</div>' if ex.get("why") else ""
        search = " ".join([str(p["id"])] + [c["name"].lower() + " " + c["hex"] for c in p["colors"]])
        cards.append(f"""<div class="card{' rec' if ex.get('rec') else ''}" data-tags="{' '.join(p['tags'])}" data-search="{html.escape(search)}">
<div class="strip">{strip}</div><div class="meta">{head} &middot; {len(p['colors'])} colors {tags}{why}</div>
<div class="modes">{''.join(sites)}</div><div class="chk">{''.join(chks)}</div></div>""")
    bar = ""
    if toolbar:
        views = "".join('<button data-view="%s"%s>%s</button>' % (v, ' class="on"' if v == "both" else "", v.title())
                        for v in ("both", "light", "dark")) if len(modes) == 2 else ""
        tagbtns = "".join('<button data-tag="%s">%s</button>' % (t, t) for t, _ in sorted(alltags.items(), key=lambda kv: -kv[1])) if len(pals_in) > 6 else ""
        search = '<input id="q" placeholder="search name, hex or #id">' if len(pals_in) > 6 else ""
        bar = f'<div class="bar">{views}{"<span class=sep></span>" if views and tagbtns else ""}{tagbtns}{search}<span class="count" id="count"></span></div>'
    intro_html = f"<p>{intro}</p>" if intro else ""
    return f"""<!doctype html><html><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>{html.escape(title)}</title><style>{PREVIEW_CSS}</style></head><body>
<header class="top"><h1>{html.escape(title)}</h1>{intro_html}<p>From <i>A Dictionary of Color Combinations</i> by Sanzo Wada (1933). Data: mattdesl/dictionary-of-colour-combinations (MIT). Every theme keeps body text &ge; 4.5:1 contrast.</p></header>
{bar}<div class="grid">{''.join(cards)}</div><script>{PREVIEW_JS}</script></body></html>"""


# ----------------------------------------------------------------------------
# CLI
# ----------------------------------------------------------------------------

def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sp = ap.add_subparsers(dest="cmd", required=True)

    a = sp.add_parser("suggest", help="plain-language brief -> ranked, distinct palettes with light+dark themes")
    a.add_argument("brief", nargs="+"); a.add_argument("--count", type=int, default=3)
    a.add_argument("--page", type=int, default=1, help="2, 3... for more options")
    a.add_argument("--size", type=int); a.add_argument("--json", action="store_true")
    a.add_argument("-o", "--out", default="wada-suggestions.html"); a.add_argument("--no-preview", action="store_true")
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
    a.add_argument("--title", default="Wada palette preview")
    a = sp.add_parser("gallery", help="write the full browsable gallery of all 348 palettes")
    a.add_argument("-o", "--out", default="wada-gallery.html")

    args = ap.parse_args(argv)
    colors, pals = load()

    def get(pid):
        if pid not in pals:
            sys.exit("palette %d does not exist (valid: 1-348)" % pid)
        return pals[pid]

    def write(path, text):
        with open(path, "w", encoding="utf-8") as fh:
            fh.write(text)
        return os.path.abspath(path)

    if args.cmd == "suggest":
        brief = " ".join(args.brief)
        res, hits, hexes = suggest(pals, colors, brief, args.count, args.page, args.size)
        if args.json:
            print(json.dumps({"brief": brief, "matched_keywords": hits, "brand_colors": hexes, "suggestions": [{
                "option": i + 1, "recommended": i == 0 and args.page == 1, "why": r["why"], "feel": r["feel"],
                "palette": palette_json(r["palette"]),
                "light": {k: rgb_to_hex(v[0]) for k, v in r["palette"]["_roles"]["light"][0].items()},
                "dark": {k: rgb_to_hex(v[0]) for k, v in r["palette"]["_roles"]["dark"][0].items()},
            } for i, r in enumerate(res)]}, indent=2))
        else:
            print('Brief: "%s"' % brief)
            print("Understood as: %s" % (", ".join(hits + hexes) if hits or hexes
                  else "(no mood keywords recognised - showing versatile, website-friendly picks)"))
            for i, r in enumerate(res):
                p = r["palette"]
                n = i + 1 + args.count * (args.page - 1)
                rec = "  <- recommended" if n == 1 else ""
                print("\nOption %d - palette #%d: %s%s" % (n, p["id"], suggestion_name(p), rec))
                print("  feel : %s" % r["feel"])
                print("  why  : %s" % r["why"])
                for m in ("light", "dark"):
                    h = {k: rgb_to_hex(v[0]) for k, v in p["_roles"][m][0].items()}
                    print("  %-5s: background %s  text %s  primary %s  accent %s" % (
                        m, h["background"], h["text"], h["primary"], h["accent"]))
                print("  colors: %s" % ", ".join("%s %s" % (c["name"], c["hex"]) for c in p["colors"]))
        if not args.no_preview and res:
            extras = {r["palette"]["id"]: {"label": "Option %d" % (i + 1 + args.count * (args.page - 1)),
                                           "why": r["why"] + "  ·  feel: " + r["feel"],
                                           "rec": i == 0 and args.page == 1} for i, r in enumerate(res)}
            path = write(args.out, render_preview([r["palette"] for r in res], title="Color suggestions",
                                                  intro='For: "%s"' % html.escape(brief), extras=extras))
            if not args.json:
                print("\npreview (light + dark side by side): %s" % path)
    elif args.cmd == "list":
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
            print("%-15s %-4d %s" % (t, n, TAG_WORDS.get(t, "")))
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
                sys.exit("no color name contains %r - try a hex, `suggest`, or `list --tags`" % q)
        for c in ranked:
            extra = "  dE=%.1f" % delta_e(target, c["lab_calc"]) if is_hex else ""
            print("%-22s %s%s  palettes: %s" % (c["name"], c["hex"], extra, ", ".join(map(str, c["combinations"]))))
    elif args.cmd == "tokens":
        print(render_tokens(get(args.id), args.mode, args.format))
    elif args.cmd == "preview":
        res = [get(i) for i in args.ids]
        modes = ("light", "dark") if args.mode == "both" else (args.mode,)
        path = write(args.out, render_preview(res, modes, title=args.title))
        print("wrote %s (%d palette%s, %s)" % (path, len(res), "" if len(res) == 1 else "s", args.mode))
    elif args.cmd == "gallery":
        path = write(args.out, render_preview(list(pals.values()), title="Wada Color Palettes: all 348 combinations",
                                              intro="Filter by mood, search by color name or hex, and switch between light, dark or both. "
                                                    "Each card shows the palette as a website theme in both modes."))
        print("wrote %s" % path)


if __name__ == "__main__":
    main()
