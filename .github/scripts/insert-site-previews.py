"""Link published browser captures in README.md when they exist."""

from pathlib import Path
import re

PROJECTS = (
    ("griddle", "Griddle", "https://trygriddle.web.app/"),
    ("icarus", "Icarus", "https://icarusproject.vercel.app/"),
)

readme = Path("README.md")
content = readme.read_text(encoding="utf-8")
for slug, name, url in PROJECTS:
    image = Path(f"assets/{slug}-site.jpg")
    if not image.is_file():
        continue
    opening = f"<!-- screenshot:{slug} -->"
    closing = f"<!-- /screenshot:{slug} -->"
    markup = f"{opening}\n\n[![Screenshot of {name}](./{image.as_posix()})]({url})\n\n{closing}"
    content, changes = re.subn(f"{re.escape(opening)}.*?{re.escape(closing)}", lambda _: markup, content, flags=re.S)
    if changes != 1:
        raise ValueError(f"Expected one {name} screenshot block, got {changes}")
readme.write_text(content, encoding="utf-8")
