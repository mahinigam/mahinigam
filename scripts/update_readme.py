#!/usr/bin/env python3
"""Refresh the auto-generated sections of README.md from the GitHub API.

Standard library only. Each section is updated independently: if one API call
fails, that section keeps its previous content instead of breaking the README.
"""
import html
import json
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
DOT_SEGMENTS = 30

LANG_COLORS = (
    "#38BDF8",  # Electric Blue
    "#818CF8",  # Electric Indigo
    "#2DD4BF",  # Mint Cyan
    "#FF2E43",  # Lightsaber Crimson Red
    "#FBBF24",  # Soft Amber
    "#64748B",  # Muted Slate (Other)
)
OTHER_COLOR = "#64748B"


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


def _format_bytes(num_bytes):
    value = float(num_bytes)
    for unit in ("B", "KB", "MB", "GB"):
        if value < 1024 or unit == "GB":
            return f"{int(value)} {unit}" if unit == "B" else f"{value:.1f} {unit}"
        value /= 1024
    return f"{value:.1f} GB"


def render_languages_svg(entries, total_bytes=None):
    width = 840
    row_start_y = 102
    row_step = 42
    footer_div_y = row_start_y + max(len(entries) - 1, 0) * row_step + 32
    height = footer_div_y + 44

    bar_x = 224.0
    dot_step = 16.5

    rows_svg = []
    for idx, entry in enumerate(entries):
        lang, pct = entry[0], float(entry[1])
        color = OTHER_COLOR if lang == "Other" else LANG_COLORS[idx % len(LANG_COLORS)]
        halo_opacity = "0.10" if lang == "Other" else "0.18"
        y = row_start_y + idx * row_step
        safe_lang = html.escape(str(lang), quote=True)
        clamped_pct = max(0.0, min(100.0, pct))
        filled = round(clamped_pct / 100.0 * DOT_SEGMENTS)
        if clamped_pct > 0 and filled == 0:
            filled = 1

        dots = []
        for dot_idx in range(DOT_SEGMENTS):
            cx = bar_x + dot_idx * dot_step
            if dot_idx < filled:
                dots.append(
                    f'<circle cx="{cx:.1f}" cy="{y}" r="7.2" fill="{color}" opacity="{halo_opacity}"/>'
                )
                dots.append(
                    f'<circle cx="{cx:.1f}" cy="{y}" r="4.1" fill="{color}"/>'
                )
            else:
                dots.append(
                    f'<circle cx="{cx:.1f}" cy="{y}" r="3.1" fill="#1E293B"/>'
                )

        rows_svg.append(
            "\n".join(
                [
                    f'    <g aria-label="{safe_lang} {clamped_pct:.1f}%">',
                    f'      <circle cx="42" cy="{y}" r="4" fill="{color}"/>',
                    f'      <text x="58" y="{y + 5}" fill="#F8FAFC" font-family="ui-sans-serif, -apple-system, BlinkMacSystemFont, \'Segoe UI\', sans-serif" font-size="14" font-weight="600">{safe_lang}</text>',
                    "      " + "".join(dots),
                    f'      <text x="802" y="{y + 5}" text-anchor="end" fill="#E2E8F0" font-family="ui-monospace, SFMono-Regular, Menlo, Monaco, Consolas, monospace" font-size="13.5" font-weight="600" style="font-variant-numeric: tabular-nums">{clamped_pct:.1f}%</text>',
                    "    </g>",
                ]
            )
        )

    footer_left = "AUTO-REFRESHED FROM GITHUB API  ·  EXCL. FORKS &amp; ARCHIVED"
    if total_bytes is not None and total_bytes > 0:
        footer_left = (
            f"AUTO-REFRESHED FROM GITHUB API  ·  "
            f"{html.escape(_format_bytes(total_bytes))} INDEXED"
        )

    count_label = f"{len(entries)} SEGMENT" if len(entries) == 1 else f"{len(entries)} SEGMENTS"
    body = "\n".join(rows_svg)

    return f"""<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {width} {height}" width="{width}" height="{height}" role="img" aria-label="Source code language distribution">
  <defs>
    <clipPath id="card-clip">
      <rect x="1" y="1" width="{width - 2}" height="{height - 2}" rx="14"/>
    </clipPath>
    <linearGradient id="surface-grad" x1="0" y1="0" x2="0" y2="1">
      <stop offset="0%" stop-color="#131B2E"/>
      <stop offset="100%" stop-color="#0E1424"/>
    </linearGradient>
    <linearGradient id="top-edge" x1="0" y1="0" x2="1" y2="0">
      <stop offset="0%" stop-color="#38BDF8" stop-opacity="0.85"/>
      <stop offset="45%" stop-color="#818CF8" stop-opacity="0.6"/>
      <stop offset="78%" stop-color="#FF2E43" stop-opacity="0.75"/>
      <stop offset="100%" stop-color="#FBBF24" stop-opacity="0.4"/>
    </linearGradient>
    <radialGradient id="glow-blue" cx="85%" cy="10%" r="52%">
      <stop offset="0%" stop-color="#38BDF8" stop-opacity="0.09"/>
      <stop offset="100%" stop-color="#38BDF8" stop-opacity="0"/>
    </radialGradient>
    <radialGradient id="glow-crimson" cx="12%" cy="92%" r="46%">
      <stop offset="0%" stop-color="#FF2E43" stop-opacity="0.06"/>
      <stop offset="100%" stop-color="#FF2E43" stop-opacity="0"/>
    </radialGradient>
    <pattern id="dot-grid" width="20" height="20" patternUnits="userSpaceOnUse">
      <circle cx="10" cy="10" r="0.85" fill="#1E293B" opacity="0.65"/>
    </pattern>
  </defs>

  <rect x="0" y="0" width="{width}" height="{height}" rx="15" fill="#0B0F1A"/>
  <g clip-path="url(#card-clip)">
    <rect x="1" y="1" width="{width - 2}" height="{height - 2}" rx="14" fill="url(#surface-grad)"/>
    <rect x="1" y="1" width="{width - 2}" height="{height - 2}" fill="url(#dot-grid)"/>
    <rect x="1" y="1" width="{width - 2}" height="{height - 2}" fill="url(#glow-blue)"/>
    <rect x="1" y="1" width="{width - 2}" height="{height - 2}" fill="url(#glow-crimson)"/>
    <rect x="0" y="0" width="{width}" height="2" fill="url(#top-edge)"/>

    <circle cx="42" cy="37" r="6.5" fill="#38BDF8" opacity="0.18"/>
    <circle cx="42" cy="37" r="3" fill="#38BDF8"/>
    <text x="58" y="41" fill="#94A3B8" font-family="ui-monospace, SFMono-Regular, Menlo, Monaco, Consolas, monospace" font-size="11" font-weight="600" letter-spacing="2.2">SOURCE CODE DISTRIBUTION</text>

    <rect x="556" y="24" width="248" height="26" rx="13" fill="#0B0F1A" stroke="#1E293B" stroke-width="1"/>
    <circle cx="574" cy="37" r="3" fill="#38BDF8"/>
    <text x="586" y="40.5" fill="#94A3B8" font-family="ui-monospace, SFMono-Regular, Menlo, Monaco, Consolas, monospace" font-size="10" font-weight="600" letter-spacing="1.2">TOP LANGUAGES • EXCL. MARKUP</text>

    <line x1="36" y1="68" x2="804" y2="68" stroke="#1E293B" stroke-width="1"/>

{body}

    <line x1="36" y1="{footer_div_y}" x2="804" y2="{footer_div_y}" stroke="#1E293B" stroke-width="1"/>
    <text x="36" y="{footer_div_y + 25}" fill="#64748B" font-family="ui-monospace, SFMono-Regular, Menlo, Monaco, Consolas, monospace" font-size="10" letter-spacing="1.1">{footer_left}</text>
    <text x="766" y="{footer_div_y + 25}" text-anchor="end" fill="#64748B" font-family="ui-monospace, SFMono-Regular, Menlo, Monaco, Consolas, monospace" font-size="10" letter-spacing="1.1">{count_label}</text>
    <circle cx="780" cy="{footer_div_y + 21.5}" r="2.5" fill="#38BDF8"/>
    <circle cx="790" cy="{footer_div_y + 21.5}" r="2.5" fill="#818CF8"/>
    <circle cx="800" cy="{footer_div_y + 21.5}" r="2.5" fill="#FF2E43"/>
  </g>
  <rect x="1" y="1" width="{width - 2}" height="{height - 2}" rx="14" fill="none" stroke="#1E293B" stroke-width="1"/>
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
