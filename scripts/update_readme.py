#!/usr/bin/env python3
"""Refresh the auto-generated sections of README.md from the GitHub API.

Standard library only. Each section is updated independently: if one API call
fails, that section keeps its previous content instead of breaking the README.
"""
import html
import json
import math
import os
import re
import sys
import tempfile
import urllib.error
import urllib.request
from collections import Counter
from pathlib import Path

USER = os.environ.get("GH_USER", "mahinigam")
TOKEN = os.environ.get("GITHUB_TOKEN")
ROOT = Path(__file__).resolve().parent.parent
README = ROOT / "README.md"
LANG_SVG = ROOT / "assets" / "languages.svg"

EXCLUDE_LANGS = {
    "Jupyter Notebook",
    "HTML",
    "CSS",
    "SCSS",
    "Less",
    "Dockerfile",
    "Makefile",
    "TeX",
}  # Exclude markup, styles, and config to reflect real programming code
TOP_LANGS = 5
MAX_EVENTS = 5

LANG_COLORS = (
    ("#00E5FF", "#7DF9FF"),  # Electric Cyan / Blue
    ("#A78BFA", "#C4B5FD"),  # Neon Violet / Indigo
    ("#00F5B8", "#7DFFD9"),  # Acid Mint / Emerald
    ("#FF1E3C", "#FF6B7F"),  # Lightsaber Crimson Red
    ("#FFD166", "#FFE8A3"),  # Solar Amber / Gold
    ("#94A3B8", "#CBD5E1"),  # Cool Silver Slate (Other)
)
OTHER_COLOR = ("#94A3B8", "#CBD5E1")
SHORT_LABELS = {
    "TypeScript": "TS",
    "Python": "PY",
    "JavaScript": "JS",
    "Rust": "RS",
    "Swift": "SW",
    "Java": "JV",
    "Go": "GO",
    "C++": "C++",
    "C#": "C#",
    "C": "C",
    "Shell": "SH",
    "Astro": "AS",
    "Other": "OTH",
}


def api(url):
    headers = {
        "Accept": "application/vnd.github+json",
        "User-Agent": "profile-readme-updater",
    }
    if TOKEN:
        headers["Authorization"] = f"Bearer {TOKEN}"
    with urllib.request.urlopen(urllib.request.Request(url, headers=headers), timeout=30) as r:
        return json.load(r)


def paged(url):
    out, page = [], 1
    while True:
        sep = "&" if "?" in url else "?"
        chunk = api(f"{url}{sep}per_page=100&page={page}")
        out += chunk
        if len(chunk) < 100:
            return out
        page += 1


def own_repos():
    repos = paged(f"https://api.github.com/users/{USER}/repos?type=owner")
    return [r for r in repos if not r["fork"]]


def build_stats(repos):
    user = api(f"https://api.github.com/users/{USER}")
    stars = sum(r["stargazers_count"] for r in repos)
    return (
        f"**{user['public_repos']}** public repositories · "
        f"**{stars}** stars earned · "
        f"**{user['followers']}** followers"
    )


def _write_atomic(path, content):
    target = Path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp_name = tempfile.mkstemp(
        prefix=f".{target.name}.", suffix=".tmp", dir=str(target.parent)
    )
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as tmp:
            tmp.write(content)
        os.replace(tmp_name, target)
    except Exception:
        try:
            os.unlink(tmp_name)
        except OSError:
            pass
        raise


def _short_label(lang):
    if lang in SHORT_LABELS:
        return SHORT_LABELS[lang]
    cleaned = re.sub(r"[^A-Za-z0-9+]", "", str(lang)).upper()
    return cleaned[:3] or "LNG"


def _format_bytes(num_bytes):
    value = float(num_bytes)
    if value >= 1_000_000:
        return f"{value / 1_000_000:.2f} MB"
    if value >= 1_000:
        return f"{value / 1_000:.0f} KB"
    return f"{int(value)} B"


def render_languages_svg(entries, total_bytes=None):
    width, height = 880, 360
    cx, cy, radius = 212, 184, 92
    n = max(len(entries), 1)
    max_val = max(
        (float(e[2]) if len(e) > 2 and e[2] else float(e[1]) for e in entries),
        default=1.0,
    ) or 1.0
    total_pct = sum(max(0.0, float(e[1])) for e in entries) or 100.0

    styled = []
    for idx, entry in enumerate(entries):
        lang = str(entry[0])
        pct = max(0.0, min(100.0, float(entry[1])))
        byte_count = int(entry[2]) if len(entry) > 2 and entry[2] is not None else None
        color, hi = OTHER_COLOR if lang == "Other" else LANG_COLORS[idx % len(LANG_COLORS)]
        styled.append((lang, pct, byte_count, color, hi))

    angles = [-math.pi / 2 + 2 * math.pi * i / n for i in range(n)] if n >= 3 else [
        -math.pi / 2 + math.pi * i for i in range(n)
    ]

    parts = [
        f'<circle cx="{cx}" cy="{cy}" r="130" fill="#00E5FF" opacity="0.045" filter="url(#glow-lg)"/>',
        f'<circle cx="{cx}" cy="{cy}" r="76" fill="#FF1E3C" opacity="0.035" filter="url(#glow-lg)"/>',
    ]

    if n >= 3:
        for level in (0.25, 0.5, 0.75, 1.0):
            rl = radius * level
            pts = [(cx + rl * math.cos(a), cy + rl * math.sin(a)) for a in angles]
            poly_str = " ".join(f"{x:.1f},{y:.1f}" for x, y in pts)
            stroke = "#243047" if level == 1.0 else "#141B29"
            sw = "0.65" if level == 1.0 else "0.5"
            dash = "" if level == 1.0 else 'stroke-dasharray="1.2 4.5"'
            parts.append(f'<polygon points="{poly_str}" fill="none" stroke="{stroke}" stroke-width="{sw}" {dash}/>')
    else:
        for level in (0.25, 0.5, 0.75, 1.0):
            rl = radius * level
            stroke = "#243047" if level == 1.0 else "#141B29"
            dash = "" if level == 1.0 else 'stroke-dasharray="1.2 4.5"'
            parts.append(f'<circle cx="{cx}" cy="{cy}" r="{rl:.1f}" fill="none" stroke="{stroke}" stroke-width="0.55" {dash}/>')

    for a in angles:
        x2, y2 = cx + radius * math.cos(a), cy + radius * math.sin(a)
        parts.append(f'<line x1="{cx}" y1="{cy}" x2="{x2:.1f}" y2="{y2:.1f}" stroke="#192233" stroke-width="0.5"/>')
        parts.append(f'<circle cx="{x2:.1f}" cy="{y2:.1f}" r="1.25" fill="#334155"/>')

    poly_pts = []
    for i, (lang, pct, byte_count, color, hi) in enumerate(styled):
        raw_val = float(byte_count) if byte_count is not None else pct
        frac = max(0.14, math.sqrt(max(0.0, raw_val) / max_val))
        px = cx + radius * frac * math.cos(angles[i])
        py = cy + radius * frac * math.sin(angles[i])
        poly_pts.append((px, py, lang, pct, byte_count, color, hi))

    if n >= 3:
        pstr = " ".join(f"{x:.1f},{y:.1f}" for x, y, *_ in poly_pts)
        parts.append(f'<polygon points="{pstr}" fill="url(#radar-fill)" stroke="url(#radar-stroke)" stroke-width="1.4" stroke-linejoin="round" filter="url(#glow-sm)"/>')
        parts.append(f'<polygon points="{pstr}" fill="none" stroke="url(#radar-stroke)" stroke-width="0.95" stroke-linejoin="round"/>')
        for i in range(n):
            x1, y1 = poly_pts[i][0], poly_pts[i][1]
            x2, y2 = poly_pts[(i + 1) % n][0], poly_pts[(i + 1) % n][1]
            for s in range(1, 7):
                t = s / 7
                dx = x1 + (x2 - x1) * t
                dy = y1 + (y2 - y1) * t
                parts.append(f'<circle cx="{dx:.1f}" cy="{dy:.1f}" r="0.72" fill="#F8FAFC" opacity="0.42"/>')
    elif n == 2:
        (x1, y1, *_), (x2, y2, *_) = poly_pts
        parts.append(f'<line x1="{x1:.1f}" y1="{y1:.1f}" x2="{x2:.1f}" y2="{y2:.1f}" stroke="url(#radar-stroke)" stroke-width="1.3" filter="url(#glow-sm)"/>')

    for i, (px, py, lang, pct, byte_count, color, hi) in enumerate(poly_pts):
        ang = angles[i]
        cos_a, sin_a = math.cos(ang), math.sin(ang)
        if abs(cos_a) < 0.2:
            anchor = "middle"
            dx, dy = 0, (-13 if sin_a < 0 else 19)
        elif cos_a > 0:
            anchor = "start"
            dx, dy = 13, (-1 if sin_a < 0 else 9)
        else:
            anchor = "end"
            dx, dy = -13, (-1 if sin_a < 0 else 9)
        lx = cx + (radius + 5) * cos_a + dx
        ly = cy + (radius + 5) * sin_a + dy
        short = html.escape(_short_label(lang), quote=True)
        parts.append(f'<circle cx="{px:.1f}" cy="{py:.1f}" r="7.5" fill="{color}" opacity="0.22"/>')
        parts.append(f'<circle cx="{px:.1f}" cy="{py:.1f}" r="3.4" fill="{hi}" filter="url(#glow-sm)"/>')
        parts.append(f'<circle cx="{px:.1f}" cy="{py:.1f}" r="1.25" fill="#FFFFFF" opacity="0.85"/>')
        parts.append(
            f'<text x="{lx:.1f}" y="{ly:.1f}" text-anchor="{anchor}" fill="{hi}" '
            f'font-family="ui-monospace, SFMono-Regular, Menlo, monospace" font-size="10" font-weight="700">'
            f'{short} <tspan fill="#64748B" font-weight="500">{pct:.1f}%</tspan></text>'
        )

    parts.append(f'<circle cx="{cx}" cy="{cy}" r="1.9" fill="#F8FAFC" opacity="0.55"/>')
    parts.append(
        f'<text x="{cx}" y="314" text-anchor="middle" fill="#475569" '
        f'font-family="ui-monospace, SFMono-Regular, Menlo, monospace" font-size="8.4" letter-spacing="1.4">'
        f'&#8730;-SCALED RADAR  &#8226;  RELATIVE FOOTPRINT</text>'
    )

    parts.append('<line x1="398" y1="74" x2="398" y2="302" stroke="#141B29" stroke-width="0.6"/>')

    parts.append('<text x="430" y="88" fill="#475569" font-family="ui-monospace, SFMono-Regular, Menlo, monospace" font-size="9" letter-spacing="1.6">LANGUAGE</text>')
    parts.append('<text x="688" y="88" text-anchor="end" fill="#475569" font-family="ui-monospace, SFMono-Regular, Menlo, monospace" font-size="9" letter-spacing="1.6">SIZE</text>')
    parts.append('<text x="844" y="88" text-anchor="end" fill="#475569" font-family="ui-monospace, SFMono-Regular, Menlo, monospace" font-size="9" letter-spacing="1.6">SHARE</text>')

    y0 = 118
    step = 34 if len(styled) <= 6 else min(34, 190 / max(len(styled), 1))
    for i, (lang, pct, byte_count, color, hi) in enumerate(styled):
        y = y0 + i * step
        safe_lang = html.escape(lang, quote=True)
        size_str = _format_bytes(byte_count) if byte_count is not None else "—"
        parts.append(f'<g aria-label="{safe_lang} {pct:.1f}%">')
        parts.append(f'  <circle cx="436" cy="{y - 4:.1f}" r="5.5" fill="{color}" opacity="0.20"/>')
        parts.append(f'  <circle cx="436" cy="{y - 4:.1f}" r="2.7" fill="{hi}" filter="url(#glow-sm)"/>')
        parts.append(f'  <text x="454" y="{y:.1f}" fill="#F8FAFC" font-family="ui-sans-serif, -apple-system, BlinkMacSystemFont, \'Segoe UI\', sans-serif" font-size="13.5" font-weight="600">{safe_lang}</text>')
        parts.append(f'  <text x="688" y="{y:.1f}" text-anchor="end" fill="#64748B" font-family="ui-monospace, SFMono-Regular, Menlo, monospace" font-size="11.5">{html.escape(size_str)}</text>')
        parts.append(f'  <text x="844" y="{y:.1f}" text-anchor="end" fill="{hi}" font-family="ui-monospace, SFMono-Regular, Menlo, monospace" font-size="13" font-weight="700">{pct:.1f}%</text>')
        parts.append('</g>')
        if i < len(styled) - 1:
            parts.append(f'<line x1="430" y1="{y + 13:.1f}" x2="844" y2="{y + 13:.1f}" stroke="#111621" stroke-width="0.55"/>')

    bx, by, bw, bh = 34, 329, 812, 4
    cur = bx
    for _, pct, _, color, _ in styled:
        w = max(3.5, (pct / total_pct) * bw - 2.5)
        parts.append(f'<rect x="{cur:.1f}" y="{by}" width="{w:.1f}" height="{bh}" rx="2" fill="{color}" opacity="0.94"/>')
        cur += w + 2.5

    header_right = "TOP LANGUAGES  •  EXCL. MARKUP"
    if total_bytes is not None and total_bytes > 0:
        header_right = f"{_format_bytes(total_bytes)}  •  TOP LANGUAGES  •  EXCL. MARKUP"

    body = "\n    ".join(parts)
    return f"""<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {width} {height}" width="{width}" height="{height}" role="img" aria-label="Source code language distribution">
  <defs>
    <clipPath id="card-clip">
      <rect x="1" y="1" width="{width - 2}" height="{height - 2}" rx="16"/>
    </clipPath>
    <linearGradient id="border-grad" x1="0" y1="0" x2="1" y2="1">
      <stop offset="0%" stop-color="#00E5FF" stop-opacity="0.48"/>
      <stop offset="45%" stop-color="#1A2233" stop-opacity="0.8"/>
      <stop offset="78%" stop-color="#FF1E3C" stop-opacity="0.44"/>
      <stop offset="100%" stop-color="#1A2233" stop-opacity="0.7"/>
    </linearGradient>
    <linearGradient id="top-beam" x1="0" y1="0" x2="1" y2="0">
      <stop offset="0%" stop-color="#00E5FF" stop-opacity="0"/>
      <stop offset="22%" stop-color="#00E5FF" stop-opacity="0.95"/>
      <stop offset="55%" stop-color="#A78BFA" stop-opacity="0.85"/>
      <stop offset="80%" stop-color="#FF1E3C" stop-opacity="0.95"/>
      <stop offset="100%" stop-color="#FF1E3C" stop-opacity="0"/>
    </linearGradient>
    <linearGradient id="radar-fill" x1="0" y1="0" x2="1" y2="1">
      <stop offset="0%" stop-color="#00E5FF" stop-opacity="0.28"/>
      <stop offset="52%" stop-color="#A78BFA" stop-opacity="0.20"/>
      <stop offset="100%" stop-color="#FF1E3C" stop-opacity="0.24"/>
    </linearGradient>
    <linearGradient id="radar-stroke" x1="0" y1="0" x2="1" y2="1">
      <stop offset="0%" stop-color="#00E5FF" stop-opacity="0.98"/>
      <stop offset="55%" stop-color="#A78BFA" stop-opacity="0.92"/>
      <stop offset="100%" stop-color="#FF1E3C" stop-opacity="0.98"/>
    </linearGradient>
    <pattern id="micro-dots" width="22" height="22" patternUnits="userSpaceOnUse">
      <circle cx="11" cy="11" r="0.52" fill="#243047" opacity="0.52"/>
    </pattern>
    <filter id="glow-sm" x="-100%" y="-100%" width="300%" height="300%">
      <feGaussianBlur stdDeviation="2.4" result="b"/>
      <feMerge><feMergeNode in="b"/><feMergeNode in="SourceGraphic"/></feMerge>
    </filter>
    <filter id="glow-lg" x="-150%" y="-150%" width="400%" height="400%">
      <feGaussianBlur stdDeviation="16" result="b"/>
      <feMerge><feMergeNode in="b"/><feMergeNode in="SourceGraphic"/></feMerge>
    </filter>
  </defs>
  <rect x="0" y="0" width="{width}" height="{height}" rx="17" fill="#000000"/>
  <g clip-path="url(#card-clip)">
    <rect x="1" y="1" width="{width - 2}" height="{height - 2}" rx="16" fill="#000000"/>
    <rect x="1" y="1" width="{width - 2}" height="{height - 2}" fill="url(#micro-dots)"/>
    <rect x="0" y="0" width="{width}" height="0.95" fill="url(#top-beam)"/>
    {body}
    <circle cx="34" cy="30" r="2.2" fill="#00E5FF" filter="url(#glow-sm)"/>
    <text x="48" y="34" fill="#94A3B8" font-family="ui-monospace, SFMono-Regular, Menlo, Monaco, Consolas, monospace" font-size="10.5" font-weight="600" letter-spacing="2.4">SOURCE CODE DISTRIBUTION</text>
    <text x="846" y="34" text-anchor="end" fill="#64748B" font-family="ui-monospace, SFMono-Regular, Menlo, Monaco, Consolas, monospace" font-size="9.5" font-weight="600" letter-spacing="1.4">{html.escape(header_right)}</text>
    <line x1="34" y1="50" x2="846" y2="50" stroke="#141B29" stroke-width="0.6"/>
  </g>
  <rect x="1" y="1" width="{width - 2}" height="{height - 2}" rx="16" fill="none" stroke="url(#border-grad)" stroke-width="0.8"/>
</svg>
"""


def build_languages(repos):
    totals = Counter()
    rate_limited = False
    for r in repos:
        if r.get("archived") or r.get("fork"):
            continue
        try:
            for lang, n in api(r["languages_url"]).items():
                if lang not in EXCLUDE_LANGS:
                    totals[lang] += n
        except urllib.error.HTTPError as err:
            if err.code in (403, 429):
                rate_limited = True
                break
            continue
        except Exception:
            continue

    if rate_limited:
        raise RuntimeError("GitHub API rate limit encountered during language scan; preserving cached distribution")

    whole = sum(totals.values())
    if not whole:
        raise RuntimeError("no language data")
    top = totals.most_common(TOP_LANGS)
    top_bytes = sum(n for _, n in top)
    other_bytes = whole - top_bytes
    entries = [(lang, n / whole * 100, n) for lang, n in top]
    if other_bytes > 0:
        entries.append(("Other", other_bytes / whole * 100, other_bytes))

    svg = render_languages_svg(entries, total_bytes=whole)
    _write_atomic(LANG_SVG, svg)

    alt_summary = ", ".join(f"{lang} {pct:.1f}%" for lang, pct, _ in entries)
    safe_alt = html.escape(f"Source code distribution: {alt_summary}", quote=True)
    return (
        "<p align=\"center\">\n"
        f"  <img src=\"./assets/languages.svg\" width=\"100%\" alt=\"{safe_alt}\" />\n"
        "</p>"
    )


def build_activity(repos):
    verbs = {
        "PushEvent": "Pushed to",
        "PullRequestEvent": "Pull request in",
        "ReleaseEvent": "Released in",
        "IssuesEvent": "Issue in",
        "CreateEvent": "Created",
    }
    candidates = []
    # Real-time repository pushes from repo metadata (bypasses GitHub events feed delay)
    for r in repos:
        name = r.get("name")
        if not name or name == USER:
            continue
        pushed = r.get("pushed_at")
        if pushed:
            candidates.append((pushed, "Pushed to", f"{USER}/{name}"))

    # Public events stream (PRs, releases, issues, etc.)
    try:
        events = api(f"https://api.github.com/users/{USER}/events/public?per_page=100")
        for e in events:
            verb = verbs.get(e["type"])
            if not verb:
                continue
            if e["type"] == "CreateEvent" and e["payload"].get("ref_type") != "repository":
                continue
            repo = e["repo"]["name"]
            if repo == f"{USER}/{USER}":
                continue
            candidates.append((e["created_at"], verb, repo))
    except Exception:
        pass

    candidates.sort(key=lambda x: x[0], reverse=True)
    seen, rows = set(), []
    for ts, verb, repo in candidates:
        day = ts[:10]
        key = (verb, repo, day)
        if key in seen:
            continue
        seen.add(key)
        rows.append(f"- `{day}` {verb} [{repo}](https://github.com/{repo})")
        if len(rows) == MAX_EVENTS:
            break
    if not rows:
        raise RuntimeError("no recent public activity")
    return "\n".join(rows)


def replace(text, name, body):
    pattern = re.compile(rf"(<!--START:{name}-->)(.*?)(<!--END:{name}-->)", re.S)
    if not pattern.search(text):
        raise RuntimeError(f"markers for '{name}' not found in README")
    return pattern.sub(lambda m: f"{m.group(1)}\n{body}\n{m.group(3)}", text)


def main():
    text = README.read_text(encoding="utf-8")
    try:
        repos = own_repos()
    except Exception as exc:
        print(f"[abort] could not list repositories: {exc}", file=sys.stderr)
        sys.exit(1)
    sections = {
        "stats": build_stats,
        "languages": build_languages,
        "activity": build_activity,
    }
    failures = 0
    for name, fn in sections.items():
        try:
            text = replace(text, name, fn(repos))
        except Exception as exc:
            failures += 1
            print(f"[skip] {name}: {exc}", file=sys.stderr)
    README.write_text(text, encoding="utf-8")
    sys.exit(1 if failures == len(sections) else 0)


if __name__ == "__main__":
    main()
