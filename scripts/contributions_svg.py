#!/usr/bin/env python3
"""Render an Aura-themed GitHub contribution matrix as SVG.

The renderer is intentionally dependency-free so it can run inside a stock
GitHub Actions runner with only the repository token. It reads the public
contribution calendar for a user and writes a deterministic SVG.
"""

from __future__ import annotations

import json
import os
import sys
import urllib.error
import urllib.request
from datetime import date
from pathlib import Path
from xml.sax.saxutils import escape

API = "https://api.github.com/graphql"
LOGIN = os.environ.get("GITHUB_LOGIN", "js24-cysec-dev")
TOKEN = os.environ.get("GITHUB_TOKEN", "")
OUTPUT = Path(os.environ.get("OUTPUT", "assets/contributions-aura.svg"))
WINDOW_WEEKS = 26

MONO = "ui-monospace, SFMono-Regular, Menlo, Consolas, monospace"

BG = "#15141B"
BG_DEEP = "#131218"
PANEL = "#1A1922"
PANEL_END = "#171620"
STROKE = "#2D2B3A"
STROKE_SOFT = "#262334"
TEXT = "#EDECEE"
MUTED = "#8B879B"
FAINT = "#5C5470"
PURPLE = "#A277FF"
MINT = "#61FFCA"
BLUE = "#82AAFF"
PEACH = "#FFCA85"
PINK = "#FF676D"

LEVEL_COLORS = ["#262334", "#3A3352", "#6E5C9E", "#A277FF", "#61FFCA"]
LEVEL_NAMES = [
    "NONE",
    "FIRST_QUARTILE",
    "SECOND_QUARTILE",
    "THIRD_QUARTILE",
    "FOURTH_QUARTILE",
]

QUERY = """
query($login: String!) {
  user(login: $login) {
    contributionsCollection {
      contributionCalendar {
        totalContributions
        weeks {
          contributionDays {
            date
            contributionCount
            contributionLevel
          }
        }
      }
    }
  }
}
"""


def fetch_calendar(login: str, token: str) -> dict:
    if not token:
        raise SystemExit("GITHUB_TOKEN is required")
    payload = json.dumps({"query": QUERY, "variables": {"login": login}}).encode()
    request = urllib.request.Request(
        API,
        data=payload,
        headers={
            "Authorization": f"bearer {token}",
            "Content-Type": "application/json",
            "User-Agent": "js24-cysec-dev/profile-renderer",
        },
        method="POST",
    )
    try:
        with urllib.request.urlopen(request, timeout=30) as response:
            body = json.load(response)
    except urllib.error.HTTPError as error:
        detail = error.read().decode("utf-8", "replace")
        raise SystemExit(f"GitHub GraphQL HTTP {error.code}: {detail}") from error
    except urllib.error.URLError as error:
        raise SystemExit(f"GitHub GraphQL unreachable: {error.reason}") from error

    if body.get("errors"):
        raise SystemExit(f"GitHub GraphQL error: {body['errors'][0].get('message')}")
    try:
        return body["data"]["user"]["contributionsCollection"]
    except (KeyError, TypeError) as error:
        raise SystemExit("GitHub GraphQL response did not contain a contribution calendar") from error


def level_value(level: str) -> int:
    try:
        return LEVEL_NAMES.index(level)
    except ValueError:
        return 0


def text(
    x: float,
    y: float,
    value: str,
    fill: str,
    *,
    size: float = 10,
    anchor: str = "start",
    weight: str | None = None,
    spacing: str | None = None,
    opacity: float | None = None,
) -> str:
    attrs = [
        f'x="{x:g}"',
        f'y="{y:g}"',
        f'fill="{fill}"',
        f'font-family="{MONO}"',
        f'font-size="{size:g}"',
        f'text-anchor="{anchor}"',
    ]
    if weight:
        attrs.append(f'font-weight="{weight}"')
    if spacing:
        attrs.append(f'letter-spacing="{spacing}"')
    if opacity is not None:
        attrs.append(f'opacity="{opacity:g}"')
    return f"<text {' '.join(attrs)}>{escape(value)}</text>"


def corner(x: float, y: float, dx: int, dy: int) -> str:
    return (
        f'<path d="M{x + dx * 12:g} {y:g}H{x:g}V{y + dy * 12:g}" '
        f'stroke="{PURPLE}" stroke-opacity="0.45" stroke-width="1"/>'
    )


def build_svg(calendar: dict, login: str) -> str:
    all_weeks = calendar["contributionCalendar"]["weeks"]
    weeks = all_weeks[-WINDOW_WEEKS:]
    days = [day for week in weeks for day in week["contributionDays"]]
    counts = [day["contributionCount"] for day in days]

    total = sum(counts)
    active = sum(1 for count in counts if count > 0)

    current_streak = 0
    index = len(counts) - 1
    if index >= 0 and counts[index] == 0:
        index -= 1
    while index >= 0 and counts[index] > 0:
        current_streak += 1
        index -= 1

    longest_streak = 0
    running = 0
    for count in counts:
        if count > 0:
            running += 1
            longest_streak = max(longest_streak, running)
        else:
            running = 0

    peak = max(days, key=lambda day: day["contributionCount"], default=None)
    peak_count = peak["contributionCount"] if peak else 0
    peak_date = peak["date"] if peak else "—"
    data_through = days[-1]["date"] if days else "—"
    window_start = days[0]["date"] if days else "—"

    # Month labels are anchored to the week that contains the first of a month.
    # The key includes the year so a December at both ends of the window shows twice.
    month_labels: list[tuple[int, str]] = []
    seen_months: set[tuple[int, str]] = set()
    for week_index, week in enumerate(weeks):
        label = None
        label_key = None
        for day in week["contributionDays"]:
            parsed = date.fromisoformat(day["date"])
            if parsed.day == 1:
                label = parsed.strftime("%b").upper()
                label_key = (parsed.year, parsed.month)
                break
        if label is None and week_index == 0 and week["contributionDays"]:
            parsed = date.fromisoformat(week["contributionDays"][0]["date"])
            label = parsed.strftime("%b").upper()
            label_key = (parsed.year, parsed.month)
        if label and label_key not in seen_months:
            month_labels.append((week_index, label))
            seen_months.add(label_key)

    width, height = 1200, 400
    panel_x, panel_y, panel_w, panel_h = 32, 94, 1136, 250
    grid_x, grid_y, step, cell = 84, 132, 28, 22
    stats_x = 862
    divider_x = 824

    parts: list[str] = []
    parts.append(
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{width}" height="{height}" '
        f'viewBox="0 0 {width} {height}" fill="none" role="img" '
        f'aria-labelledby="matrixTitle matrixDesc">'
    )
    parts.append(
        f'<title id="matrixTitle">Aura contribution matrix for {escape(login)}</title>'
    )
    parts.append(
        f'<desc id="matrixDesc">Last {WINDOW_WEEKS} weeks: {total} contributions across '
        f'{active} active days, a {current_streak}-day current streak, a '
        f'{longest_streak}-day longest streak and a {peak_count}-contribution peak day.</desc>'
    )

    parts.append("<defs>")
    parts.append(
        f'<linearGradient id="bg" x1="0" y1="0" x2="{width}" y2="{height}" '
        'gradientUnits="userSpaceOnUse">'
        f'<stop stop-color="{BG_DEEP}"/>'
        f'<stop offset="0.55" stop-color="{BG}"/>'
        f'<stop offset="1" stop-color="{BG_DEEP}"/>'
        "</linearGradient>"
    )
    parts.append(
        f'<linearGradient id="panel" x1="{panel_x}" y1="{panel_y}" '
        f'x2="{panel_x + panel_w}" y2="{panel_y + panel_h}" '
        'gradientUnits="userSpaceOnUse">'
        f'<stop stop-color="{PANEL}"/>'
        f'<stop offset="1" stop-color="{PANEL_END}"/>'
        "</linearGradient>"
    )
    parts.append(
        f'<linearGradient id="accent" x1="{panel_x}" y1="0" '
        f'x2="{panel_x + panel_w}" y2="0" gradientUnits="userSpaceOnUse">'
        f'<stop stop-color="{PURPLE}" stop-opacity="0"/>'
        f'<stop offset="0.2" stop-color="{PURPLE}" stop-opacity="0.8"/>'
        f'<stop offset="0.8" stop-color="{MINT}" stop-opacity="0.8"/>'
        f'<stop offset="1" stop-color="{MINT}" stop-opacity="0"/>'
        "</linearGradient>"
    )
    parts.append(
        f'<radialGradient id="aura" cx="0" cy="0" r="1" '
        'gradientTransform="translate(1010 80) rotate(90) scale(240 480)" '
        'gradientUnits="userSpaceOnUse">'
        f'<stop stop-color="{PURPLE}" stop-opacity="0.16"/>'
        f'<stop offset="1" stop-color="{PURPLE}" stop-opacity="0"/>'
        "</radialGradient>"
    )
    parts.append(
        f'<pattern id="grid" width="32" height="32" patternUnits="userSpaceOnUse">'
        f'<path d="M32 0H0V32" stroke="{STROKE}" stroke-opacity="0.55"/>'
        "</pattern>"
    )
    parts.append(
        '<pattern id="scan" width="4" height="4" patternUnits="userSpaceOnUse">'
        '<rect width="4" height="1" fill="#000000" fill-opacity="0.18"/>'
        "</pattern>"
    )
    parts.append(
        '<filter id="glow" x="-80%" y="-80%" width="260%" height="260%">'
        '<feGaussianBlur stdDeviation="3" result="blur"/>'
        '<feMerge><feMergeNode in="blur"/><feMergeNode in="SourceGraphic"/></feMerge>'
        "</filter>"
    )
    parts.append("</defs>")

    parts.append(f'<rect width="{width}" height="{height}" rx="18" fill="url(#bg)"/>')
    parts.append(f'<rect width="{width}" height="{height}" rx="18" fill="url(#grid)"/>')
    parts.append(f'<rect width="{width}" height="{height}" rx="18" fill="url(#aura)"/>')
    parts.append(f'<rect width="{width}" height="{height}" rx="18" fill="url(#scan)"/>')
    parts.append(
        f'<rect x="0.5" y="0.5" width="{width - 1}" height="{height - 1}" '
        f'rx="17.5" stroke="{STROKE}"/>'
    )

    # Terminal chrome
    parts.append(f'<circle cx="28" cy="26" r="5" fill="{PINK}"/>')
    parts.append(f'<circle cx="44" cy="26" r="5" fill="{PEACH}"/>')
    parts.append(f'<circle cx="60" cy="26" r="5" fill="{MINT}"/>')
    parts.append(text(80, 30, f"root@{login}: ~/contributions", MUTED, size=11))
    parts.append(text(1160, 30, "AURA // MATRIX", PURPLE, size=10, anchor="end", spacing="2", opacity=0.8))
    parts.append(f'<line x1="20" y1="44" x2="1180" y2="44" stroke="{STROKE}"/>')

    # Header
    parts.append(text(40, 78, "[ CONTRIBUTION MATRIX ]", MINT, size=11, spacing="2"))
    parts.append(text(1160, 78, f"PUBLIC ACTIVITY // LAST {WINDOW_WEEKS}W", MUTED, size=9.5, anchor="end", spacing="1.2"))

    # Panel
    parts.append(
        f'<rect x="{panel_x}" y="{panel_y}" width="{panel_w}" height="{panel_h}" '
        f'rx="12" fill="url(#panel)" stroke="{STROKE}"/>'
    )
    parts.append(
        f'<rect x="{panel_x}" y="{panel_y}" width="{panel_w}" height="1" fill="url(#accent)"/>'
    )
    parts.append(corner(panel_x + 10, panel_y + 10, 1, 1))
    parts.append(corner(panel_x + panel_w - 10, panel_y + 10, -1, 1))
    parts.append(corner(panel_x + 10, panel_y + panel_h - 10, 1, -1))
    parts.append(corner(panel_x + panel_w - 10, panel_y + panel_h - 10, -1, -1))

    # The rail separates the calendar from the readout.
    parts.append(
        f'<line x1="{divider_x}" y1="{panel_y + 24}" x2="{divider_x}" '
        f'y2="{panel_y + panel_h - 24}" stroke="{STROKE}"/>'
    )

    # Month labels
    for week_index, label in month_labels:
        parts.append(text(grid_x + week_index * step, grid_y - 14, label, MUTED, size=8.5, spacing="0.8"))

    # Day labels
    for row, label in ((1, "MON"), (3, "WED"), (5, "FRI")):
        parts.append(
            text(grid_x - 12, grid_y + row * step + 15, label, FAINT, size=8, anchor="end", spacing="0.8")
        )

    # Contribution cells
    for week_index, week in enumerate(weeks):
        for row, day in enumerate(week["contributionDays"]):
            level = level_value(day["contributionLevel"])
            x = grid_x + week_index * step
            y = grid_y + row * step
            count = day["contributionCount"]
            noun = "contribution" if count == 1 else "contributions"
            tooltip = f"{day['date']} · {count} {noun}" if count else f"{day['date']} · no contributions"
            if level == 4:
                parts.append(
                    f'<rect x="{x}" y="{y}" width="{cell}" height="{cell}" rx="4" '
                    f'fill="{LEVEL_COLORS[level]}" opacity="0.4" filter="url(#glow)">'
                    f"<title>{escape(tooltip)}</title></rect>"
                )
            parts.append(
                f'<rect x="{x}" y="{y}" width="{cell}" height="{cell}" rx="4" '
                f'fill="{LEVEL_COLORS[level]}" stroke="{STROKE_SOFT}" stroke-width="0.6">'
                f"<title>{escape(tooltip)}</title></rect>"
            )

    # Legend
    legend_y = 330
    parts.append(text(grid_x, legend_y + 8, "LESS", FAINT, size=8, spacing="0.8"))
    for level, color in enumerate(LEVEL_COLORS):
        lx = grid_x + 38 + level * 11
        parts.append(f'<rect x="{lx}" y="{legend_y}" width="8" height="8" rx="2" fill="{color}"/>')
    parts.append(text(grid_x + 38 + 5 * 11 + 4, legend_y + 8, "MORE", FAINT, size=8, spacing="0.8"))

    # Stats readout
    stat_rows = [
        ("TOTAL", f"{total}", MINT),
        ("ACTIVE", f"{active}", PURPLE),
        ("PEAK", f"{peak_count}", PEACH),
    ]
    for index, (label, value, color) in enumerate(stat_rows):
        y = panel_y + 48 + index * 60
        parts.append(text(stats_x, y, label, FAINT, size=8, spacing="1.6"))
        parts.append(text(stats_x, y + 28, value, color, size=28, weight="700"))
    parts.append(text(stats_x, panel_y + 226, f"PEAK {peak_date}", FAINT, size=7.5, spacing="0.6"))
    parts.append(text(stats_x, panel_y + 240, f"SINCE {window_start}", FAINT, size=7.5, spacing="0.6"))

    # Footer
    parts.append(text(40, 370, "// contributions.render · automated daily", FAINT, size=9, spacing="0.8"))
    parts.append(text(1160, 370, f"DATA THROUGH {data_through}", FAINT, size=9, anchor="end", spacing="1.2"))
    parts.append(text(40, 386, "AURA // #A277FF · #61FFCA · #82AAFF", FAINT, size=8, spacing="0.8", opacity=0.8))
    parts.append(text(1052, 386, "SIGNAL", MUTED, size=8, anchor="end", spacing="1.2"))
    for index in range(5):
        parts.append(
            f'<rect x="{1062 + index * 9}" y="380" width="6" height="6" rx="1" '
            f'fill="{PURPLE}" opacity="0.75"/>'
        )
    parts.append(text(1160, 386, "100%", MUTED, size=8, anchor="end", spacing="1.2"))

    parts.append("</svg>")
    return "\n".join(parts) + "\n"


def main() -> None:
    calendar = fetch_calendar(LOGIN, TOKEN)
    svg = build_svg(calendar, LOGIN)
    OUTPUT.parent.mkdir(parents=True, exist_ok=True)
    OUTPUT.write_text(svg, encoding="utf-8")
    print(f"wrote {OUTPUT} ({len(svg):,} bytes)")


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        sys.exit(130)
