"""Render public GitHub activity to script-free SVGs for the profile README."""

import json
import os
import re
import sys
from datetime import date
from html import escape
from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import quote
from urllib.request import Request, urlopen

ASSETS = Path("assets")
PALETTE = ("#dcd8e9", "#9c94ea", "#746ae1", "#4839dd", "#1409d0")
CALENDAR_QUERY = """
query ProfileCalendar($login: String!) {
  user(login: $login) {
    contributionsCollection {
      contributionCalendar {
        totalContributions
        weeks { contributionDays { date contributionCount } }
      }
    }
  }
}
"""


def fetch(url, *, data=None, headers=None):
    request = Request(url, data=data, headers={"User-Agent": "profile-activity", **(headers or {})})
    with urlopen(request, timeout=20) as response:
        return response.read().decode("utf-8")


class Achievements(HTMLParser):
    """Collect names from the public achievement images, excluding site decorations."""

    def __init__(self):
        super().__init__()
        self.names = {}

    def handle_starttag(self, tag, attributes):
        if tag != "img":
            return
        attrs = dict(attributes)
        alt = attrs.get("alt") or ""
        src = attrs.get("src") or ""
        match = re.fullmatch(r"Achievement:\s*(.+)", alt.strip(), re.I)
        if not match or "/images/modules/profile/achievements/" not in src:
            return
        tier = re.search(r"-(bronze|silver|gold)\.[a-z0-9]+(?:[?#]|$)", src, re.I)
        name = match[1]
        key = name.casefold()
        if tier:
            self.names[key] = f"{name} ({tier[1].title()})"
        else:
            self.names.setdefault(key, name)


def svg_shell(title, height, body, description=""):
    return f'''<svg xmlns="http://www.w3.org/2000/svg" width="1160" height="{height}" viewBox="0 0 1160 {height}" role="img" aria-labelledby="title desc">
  <title id="title">{escape(title)}</title>
  <desc id="desc">{escape(description or title)}</desc>
  <rect x="1" y="1" width="1158" height="{height - 2}" fill="#f7f6f2" stroke="#d8d6cf"/>
  <g font-family="-apple-system, BlinkMacSystemFont, Segoe UI, system-ui, sans-serif">
{body}
  </g>
</svg>
'''


def label(x, y, text, *, size=16, color="#55534e", anchor="start"):
    return f'<text x="{x}" y="{y}" fill="{color}" font-size="{size}" text-anchor="{anchor}">{escape(text)}</text>'


def draw_calendar(calendar, badge_names=()):
    weeks = calendar["weeks"]
    days = [d for week in weeks for d in week["contributionDays"]]
    if not 1 <= len(weeks) <= 54 or not days:
        raise ValueError("GitHub returned an incomplete contribution calendar")
    maximum = max(d["contributionCount"] for d in days)
    active_days = sum(d["contributionCount"] > 0 for d in days)
    total = calendar["totalContributions"]
    spacing = 18
    start_x = 81 + (54 - len(weeks)) * spacing
    last_x = start_x + (len(weeks) - 1) * spacing
    elements = [label(54, 52, "GitHub activity", size=29, color="#0a0a0a")]
    elements.append(label(1106, 49, "PUBLIC · PAST YEAR", size=15, anchor="end"))
    for x, number, title in [
        (56, total, "Contributions"), (390, active_days, "Active days"), (724, maximum, "Most in a day"),
    ]:
        elements.append(label(x, 108, f"{number:,}", size=53, color="#0a0a0a"))
        elements.append(label(x, 133, title, size=19, color="#55534e"))
    elements.append('<path d="M55 152H1105" stroke="#d8d6cf"/>')
    nodes = []
    months = []
    previous_month = None
    next_label_column = 0
    for column, week in enumerate(weeks):
        for entry in week["contributionDays"]:
            day = date.fromisoformat(entry["date"])
            count = entry["contributionCount"]
            row = (day.weekday() + 1) % 7
            x = start_x + column * spacing - row * 3
            y = 211 + row * 15
            if day.month != previous_month:
                if column >= next_label_column and x < 1090:
                    months.append(label(start_x + column * spacing, 182, day.strftime("%b"), size=15, color="#55534e"))
                    next_label_column = column + 3
                previous_month = day.month
            level = 0 if count == 0 else 1 + (count - 1) * 3 // max(1, maximum - 1)
            nodes.append((row, column, x, y, day, count, level))
    elements.extend(months)
    for row, column, x, y, day, count, level in sorted(nodes):
        lift = 0 if not count else 4 + level * 3
        top = y - lift
        if lift:
            elements.append(f'<path d="M{x-3},{top+10}h14v{lift}h-14z" fill="#4036a9"/><path d="M{x+11},{top+10}l3,-10v{lift}l-3,10z" fill="#695fd2"/>')
        opacity = ".92" if level else ".76"
        elements.append(f'<path d="M{x},{top}h14l-3,10h-14z" fill="{PALETTE[level]}" opacity="{opacity}"><title>{day.isoformat()} · {count} contributions</title></path>')
        if count:
            delay = .12 + column / max(1, len(weeks) - 1) * 2.2
            elements.append(f'<path class="spark" style="animation-delay:{delay:.3f}s" d="M{x},{top}h14l-3,10h-14z" fill="#d9d4ff" opacity="0"/>')
    elements.append(f'<path class="sweep" d="M{start_x},196l-18,121h60l18,-121z" fill="url(#scanner)" opacity="0"/>')
    for index, color in enumerate(PALETTE):
        elements.append(f'<rect x="{976 + index * 17}" y="348" width="12" height="12" rx="2" fill="{color}"/>')
    elements.extend([
        label(50, 358, "DAILY CONTRIBUTIONS", size=15, color="#55534e"),
        label(967, 358, "Less", size=14, anchor="end"),
        label(1102, 358, "More", size=14, anchor="end"),
    ])
    names = ", ".join(sorted(badge_names, key=str.casefold))
    height = 390
    if names:
        elements.append(label(50, 389, "GitHub badges · " + names, size=16, color="#1409d0"))
        height = 419
    description = f"{total:,} public contributions across {active_days} active days. Highest day: {maximum}."
    if names:
        description += " Public GitHub badges: " + names + "."
    rendered = svg_shell("Animated GitHub contribution calendar", height, "\n".join(elements), description)
    travel = last_x - start_x + 18
    effects = f'''
  <defs>
    <linearGradient id="scanner"><stop stop-color="#9086e7" stop-opacity="0"/><stop offset=".62" stop-color="#1409d0" stop-opacity=".33"/><stop offset="1" stop-color="#1409d0" stop-opacity="0"/></linearGradient>
  </defs>
  <style>
    .sweep {{ animation: traverse 2.55s ease-out 1 both; }}
    .spark {{ animation: flare .85s ease-out 1 both; }}
    @keyframes traverse {{ 0% {{ opacity:0; transform:translateX(-45px); }} 11%, 80% {{ opacity:1; }} 100% {{ opacity:0; transform:translateX({travel}px); }} }}
    @keyframes flare {{ 0%,100% {{ opacity:0; }} 35% {{ opacity:.88; }} }}
    @media (prefers-reduced-motion: reduce) {{ .sweep, .spark {{ animation:none; }} }}
  </style>'''
    return rendered.replace("  <rect", effects + "\n  <rect", 1)


def draw_achievements(names):
    words = sorted(names, key=str.casefold)
    elements = [label(38, 37, "PUBLIC ACHIEVEMENTS", size=17, color="#0a0a0a")]
    if not words:
        elements.append(label(38, 67, "Open the GitHub achievements page for the current badge list."))
        return svg_shell("Public GitHub achievements", 93, "\n".join(elements))
    for row, start in enumerate(range(0, len(words), 4)):
        for column, name in enumerate(words[start:start + 4]):
            x, y = 38 + column * 275, 62 + row * 44
            elements.append(f'<rect x="{x}" y="{y}" width="257" height="32" rx="7" fill="#e8e6fa"/>')
            elements.append(label(x + 13, y + 21, name, size=14, color="#1409d0"))
    return svg_shell("Public GitHub achievements", 80 + 44 * ((len(words) + 3) // 4), "\n".join(elements), ", ".join(words))


def main():
    login = os.environ["PROFILE_LOGIN"]
    payload = json.dumps({"query": CALENDAR_QUERY, "variables": {"login": login}}).encode()
    result = json.loads(fetch(
        "https://api.github.com/graphql", data=payload,
        headers={"Authorization": "Bearer " + os.environ["GH_TOKEN"], "Content-Type": "application/json"},
    ))
    if result.get("errors"):
        raise RuntimeError("GitHub GraphQL returned errors: " + "; ".join(e["message"] for e in result["errors"]))
    calendar = result["data"]["user"]["contributionsCollection"]["contributionCalendar"]
    ASSETS.mkdir(exist_ok=True)
    achievements = Achievements()
    try:
        public_page = fetch("https://github.com/" + quote(login, safe="") + "?tab=achievements")
        achievements.feed(public_page)
        image = draw_achievements(achievements.names.values())
        (ASSETS / "achievements.svg").write_text(image, encoding="utf-8")
        if not achievements.names:
            print("No recognizable public achievement badges returned. See the linked GitHub tab.", file=sys.stderr)
    except (OSError, UnicodeError) as error:
        print(f"Could not refresh achievements: {error}", file=sys.stderr)
    (ASSETS / "contributions.svg").write_text(draw_calendar(calendar, achievements.names.values()), encoding="utf-8")


if __name__ == "__main__":
    main()
