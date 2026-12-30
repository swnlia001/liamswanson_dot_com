"""Checks that the parts copied into every page still match.

    python3 tools/check_pages.py

The menu, footer and security line are repeated in each page, because the site
has no build step. Run by .github/workflows/checks.yml.
"""

import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
MODEL = "experience/index.html"  # the page the others are compared with
CURRENT = ' aria-current="page"'
PARTS = {
    "menu": r'<button class="burger".*?</nav>',
    "footer": r"<footer.*?</footer>",
    "security line": r'<meta http-equiv="Content-Security-Policy"[^>]*>',
}


def read_parts(page):
    """Returns each shared part, or None where it is missing or repeated."""
    found = {name: re.findall(pattern, page, re.S) for name, pattern in PARTS.items()}
    return {name: matches[0] if len(matches) == 1 else None for name, matches in found.items()}


def check(root):
    pages = {path.relative_to(root).as_posix(): path.read_text(encoding="utf-8")
             for path in sorted([root / "index.html", *root.glob("*/index.html")])}
    problems = []
    model = {name: part and part.replace(CURRENT, "") for name, part in read_parts(pages[MODEL]).items()}
    menu = re.findall(r'<a href="([^"]*)"', model["menu"] or "")

    for name, page in pages.items():
        parts = read_parts(page)
        for part, text in parts.items():
            if text is None:
                problems.append(f"{name}: the {part} is missing or repeated")
            elif text.replace(CURRENT, "") != model[part]:
                problems.append(f"{name}: the {part} differs from {MODEL}")

        address = "/" + name.removesuffix("index.html")
        expected = [address] if address in menu else []
        marked = re.findall(rf'<a href="([^"]*)"{CURRENT}', page)
        if marked != expected or page.count(CURRENT) != len(expected):
            problems.append(f"{name}: the wrong menu link is marked as the current page")

    for address in menu:
        if f"{address.strip('/')}/index.html" not in pages:
            problems.append(f"{MODEL}: the menu links to {address}, which is not a page")
    return pages, problems


if __name__ == "__main__":
    pages, problems = check(ROOT)
    if problems:
        sys.exit("\n".join(problems))
    print(f"The menu, footer and security line match on all {len(pages)} pages.")
