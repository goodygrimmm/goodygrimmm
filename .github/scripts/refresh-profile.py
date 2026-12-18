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
PALETTE = ("#242039", "#4939a3", "#6b54e3", "#a695ff", "#dfd5ff")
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
  <rect x="1" y="1" width="1158" height="{height - 2}" rx="16" fill="#100e1c" stroke="#4c416e"/>
  <g font-family="ui-monospace, Consolas, monospace">
{body}
  </g>
</svg>
'''


def label(x, y, text, *, size=16, color="#d6ccf5", anchor="start"):
    return f'<text x="{x}" y="{y}" fill="{color}" font-size="{size}" text-anchor="{anchor}">{escape(text)}</text>'


def draw_calendar(calendar):
    weeks = calendar["weeks"]
    if not 1 <= len(weeks) <= 54 or not any(week["contributionDays"] for week in weeks):
        raise ValueError("GitHub returned an incomplete contribution calendar")
    counts = [d["contributionCount"] for w in weeks for d in w["contributionDays"] if d["contributionCount"] > 0]
    maximum = max(counts, default=0)
    total = calendar["totalContributions"]
    spacing = 20
    start_x = 1150 - len(weeks) * spacing
    elements = [
        label(38, 40, "CONTRIBUTION ACTIVITY", size=20, color="#faf7ff"),
        label(1122, 40, f"{total:,} contributions / past year", anchor="end"),
    ]
    previous_month = None
    next_month_label = 0
    for column, week in enumerate(weeks):
        x = start_x + column * spacing
        for entry in week["contributionDays"]:
            day = date.fromisoformat(entry["date"])
            count = entry["contributionCount"]
            if day.month != previous_month:
                if column >= next_month_label and x <= 1108:
                    elements.append(label(x, 74, day.strftime("%b"), size=14))
                    next_month_label = column + 3
                previous_month = day.month
            row = (day.weekday() + 1) % 7
            level = 0 if count == 0 else 1 + (count - 1) * 3 // max(1, maximum - 1)
            elements.append(f'<rect x="{x}" y="{89 + row * spacing}" width="15" height="15" rx="3" fill="{PALETTE[level]}"><title>{day.isoformat()} · {count} contributions</title></rect>')
    for index, color in enumerate(PALETTE):
        elements.append(f'<rect x="{995 + index * 17}" y="251" width="12" height="12" rx="2" fill="{color}"/>')
    elements.extend([
        label(38, 262, "PUBLIC GITHUB ACTIVITY", size=14),
        label(981, 262, "Less", size=13, anchor="end"),
        label(1122, 262, "More", size=13, anchor="end"),
        f'<rect class="scan" x="{start_x}" y="87" width="56" height="139" rx="6" fill="url(#light)" opacity="0"/>',
    ])
    rendered = svg_shell("GitHub contribution calendar", 284, "\n".join(elements), f"{total:,} contributions in the past year. Open the profile for the contribution history.")
    effects = f'''
    <defs>
      <linearGradient id="light"><stop stop-color="#dfd5ff" stop-opacity="0"/><stop offset="0.76" stop-color="#dfd5ff" stop-opacity="0.47"/><stop offset="1" stop-color="#dfd5ff" stop-opacity="0"/></linearGradient>
    </defs>
    <style>
      .scan {{ animation: sweep 3.5s ease-in-out 1 both; }}
      @keyframes sweep {{ 0% {{ opacity:0; transform:translateX(-56px); }} 12%, 86% {{ opacity:1; }} 100% {{ opacity:0; transform:translateX({len(weeks) * spacing - 40}px); }} }}
      @media (prefers-reduced-motion: reduce) {{ .scan {{ animation:none; }} }}
    </style>'''
    return rendered.replace("  <rect", effects + "\n  <rect", 1)


def draw_achievements(names):
    words = sorted(names, key=str.casefold)
    elements = [label(38, 37, "PUBLIC ACHIEVEMENTS", size=17, color="#faf7ff")]
    if not words:
        elements.append(label(38, 67, "Open the GitHub achievements page for the current badge list."))
        return svg_shell("Public GitHub achievements", 93, "\n".join(elements))
    for row, start in enumerate(range(0, len(words), 4)):
        for column, name in enumerate(words[start:start + 4]):
            x, y = 38 + column * 275, 62 + row * 44
            elements.append(f'<rect x="{x}" y="{y}" width="257" height="32" rx="7" fill="#282044"/>')
            elements.append(label(x + 13, y + 21, name, size=14, color="#e9e2ff"))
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
    (ASSETS / "contributions.svg").write_text(draw_calendar(calendar), encoding="utf-8")

    try:
        public_page = fetch("https://github.com/" + quote(login, safe="") + "?tab=achievements")
        achievements = Achievements()
        achievements.feed(public_page)
        image = draw_achievements(achievements.names.values())
        (ASSETS / "achievements.svg").write_text(image, encoding="utf-8")
        if not achievements.names:
            print("No recognizable public achievement badges returned. See the linked GitHub tab.", file=sys.stderr)
    except (OSError, UnicodeError) as error:
        print(f"Could not refresh achievements: {error}", file=sys.stderr)


if __name__ == "__main__":
    main()
