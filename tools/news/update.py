"""Adds, changes or removes a tile on the News page.

    update.py --entry entry.json --owner 1234 --reply reply.md
    update.py --remove 12

An entry is a GitHub issue made with .github/ISSUE_TEMPLATE/linkedin-post.yml.
Every post is kept in news/posts.json, with its photo in news/photos/, and the
newest are written into news/index.html. Run by .github/workflows/news.yml and
tested by test_update.py.
"""

import argparse
import hashlib
import html
import io
import json
import re
import time
import unicodedata
import urllib.request
from datetime import date, datetime, timedelta
from pathlib import Path
from urllib.parse import urlsplit

from PIL import Image, ImageCms, ImageOps

NEWS = Path(__file__).resolve().parents[2] / "news"
SHOWN = 8
LABELS = ["Post text", "Link to the post", "Photo", "Photo description", "Title", "Date"]
UPLOAD = re.compile(r"https://github\.com/user-attachments/assets/[0-9a-f-]{36}(?![\w-])")
MAX_BYTES = 25_000_000
MAX_SIDE = 1200


class Problem(Exception):
    """Something for the owner to fix, worded for them."""


# ---------- Reading an entry ----------

def read_fields(body):
    """Splits an entry into its fields, or returns None if it is not one."""
    body = (body or "").replace("\r\n", "\n")
    # The first group is greedy, so the post itself can contain a label.
    pattern = r"\s*### " + r"\n(.*)\n### ".join(map(re.escape, LABELS)) + r"\n(.*)"
    match = re.fullmatch(pattern, body, re.S)
    if not match:
        return None
    values = [value.strip() for value in match.groups()]
    values = ["" if value == "_No response_" else value for value in values]
    fenced = re.fullmatch(r"(`{3,})text\n(.*?)\n?\1", values[0], re.S)
    if fenced:
        values[0] = fenced[2]
    return dict(zip(LABELS, values))


def looks_like_form(body):
    return any(f"### {label}" in (body or "") for label in LABELS[:2])


def tidy(text):
    """Undoes LinkedIn's quirks: styled letters, and "hashtag" before each tag."""
    text = re.sub(r"[\U0001D400-\U0001D7FF]", lambda m: unicodedata.normalize("NFKC", m[0]), text)
    text = "".join(c for c in text if c == "\n" or unicodedata.category(c) != "Cc")
    text = re.sub(r"\bhashtag\s*#\s*(?=\w)", "#", text)
    return re.sub(r"(\s*#\w+)+\s*$", "", text).strip()  # closing row of tags


def shorten(text, limit):
    text = " ".join(text.split())
    if len(text) <= limit:
        return text
    return text[:limit].rsplit(" ", 1)[0].rstrip(" ,;:.–—-") + "…"


def split_title(text):
    """Takes the first sentence or line as the title; returns it and the rest."""
    line = text.split("\n", 1)[0]
    end = len(line)
    for stop in re.finditer(r"[.!?…]+(?=\s)", line):
        if stop.end() >= 12 and not re.search(r"\b(Dr|Prof|Mr|Mrs|Ms|St|vs|e\.g|i\.e|[A-Z])\.$", line[:stop.end()]):
            end = stop.end()
            break
    title = " ".join(line[:end].split())
    if len(title) > 90:
        return shorten(title, 80), text
    return title.rstrip(".:"), text[end:].strip()


def read_date(value, default):
    if not value:
        return default
    value = re.sub(r"(?<=\d)(st|nd|rd|th)\b", "", value.replace(",", " "))
    value = " ".join(value.split())
    for form in ("%Y-%m-%d", "%d/%m/%Y", "%d %B %Y", "%d %b %Y", "%B %d %Y", "%b %d %Y"):
        try:
            found = datetime.strptime(value, form).date()
        except ValueError:
            continue
        if date(2003, 1, 1) <= found <= date.today() + timedelta(days=1):
            return found
        raise Problem("The date is in the future or too long ago. Please check it.")
    raise Problem("I couldn't read the date. Please write it like 14 March 2026.")


def read_link(value):
    try:
        parts = urlsplit(value)
        host = parts.hostname or ""
    except ValueError:
        parts, host = None, ""
    if (not parts or parts.scheme != "https" or re.search(r"\s", value) or len(parts.path) < 2
            or parts.netloc != host or not (host == "linkedin.com" or host.endswith(".linkedin.com"))):
        raise Problem("The link should start with https://www.linkedin.com/ and lead to the post. "
                      "On LinkedIn, open the post's “…” menu and choose “Copy link to post”.")
    return f"https://{host}{parts.path}"  # without tracking codes


# ---------- Photos ----------

def download(url):
    for attempt in range(3):
        try:
            with urllib.request.urlopen(url, timeout=30) as response:
                data = response.read(MAX_BYTES + 1)
            break
        except OSError:
            if attempt == 2:
                raise Problem("I couldn't fetch the photo. Please upload it again.")
            time.sleep(3)
    if len(data) > MAX_BYTES:
        raise Problem("The photo is over 25 MB. Please upload a smaller one.")
    return data


def save_photo(number, field, alt):
    """Saves a small copy without hidden details such as the location."""
    if not field:
        return None
    link = UPLOAD.search(field)
    if not link:
        raise Problem("I couldn't find the photo. Please drag it into the Photo box and wait for the upload to finish.")
    name = f"{number}-{hashlib.sha256(link[0].encode()).hexdigest()[:8]}.webp"
    path = NEWS / "photos" / name
    if not path.exists():
        data = download(link[0])
        try:
            image = Image.open(io.BytesIO(data), formats=["JPEG", "PNG", "WEBP", "GIF"])
            profile = image.info.get("icc_profile")
            image = ImageOps.exif_transpose(image)
            if profile and image.mode == "RGB":
                image = ImageCms.profileToProfile(image, io.BytesIO(profile), ImageCms.createProfile("sRGB"))
            image = image.convert("RGBA")
            image.thumbnail((MAX_SIDE, MAX_SIDE))
            flat = Image.new("RGB", image.size, "white")
            flat.paste(image, mask=image.getchannel("A"))
        except (OSError, ValueError, SyntaxError, ImageCms.PyCMSError, Image.DecompressionBombError):
            raise Problem("I couldn't open the photo. Please use a JPEG or PNG image, not a video.")
        path.parent.mkdir(exist_ok=True)
        flat.save(path, "WEBP", quality=82, method=6)
    with Image.open(path) as saved:
        width, height = saved.size
    return {"file": name, "width": width, "height": height, "alt": shorten(alt, 300)}


def read_post(entry):
    """Turns an entry into a post, or returns None if it was not made with the form."""
    fields = read_fields(entry["body"])
    if fields is None:
        return None
    text = tidy(fields["Post text"])
    if not text:
        raise Problem("The post text is empty.")
    link = read_link(fields["Link to the post"])
    posted = read_date(fields["Date"], date.fromisoformat(entry["created_at"][:10]))
    title = shorten(tidy(fields["Title"]), 90)
    if not title:
        title, text = split_title(text)
    return {
        "entry": entry["number"],
        "date": posted.isoformat(),
        "title": title,
        "text": shorten(text, 300),
        "link": link,
        "photo": save_photo(entry["number"], fields["Photo"], fields["Photo description"]),
    }


# ---------- Writing the page ----------

def tile(post):
    e = html.escape
    day = date.fromisoformat(post["date"])
    photo = post["photo"]
    lines = [f'        <li class="tile{" has-photo" if photo else ""}">']
    if photo:
        alt = photo["alt"] or f"Photo from the post “{post['title']}”"
        lines += [
            '          <div class="photo">',
            f'            <img src="/news/photos/{photo["file"]}" width="{photo["width"]}" height="{photo["height"]}" alt="{e(alt)}" loading="lazy">',
            '          </div>',
        ]
    lines += [
        '          <div class="tile-head">',
        f'            <p class="when"><time datetime="{day}">{day.day} {day:%B %Y}</time></p>',
        f'            <h2>{e(post["title"])}</h2>',
        '          </div>',
        '          <div class="tile-body">',
    ]
    if post["text"]:
        lines.append(f'            <p class="summary">{e(post["text"])}</p>')
    lines += [
        f'            <a class="read" href="{e(post["link"])}" aria-label="Read on LinkedIn: {e(post["title"])}">Read on LinkedIn</a>',
        '          </div>',
        '        </li>',
    ]
    return lines


def write_page(posts):
    if posts:
        main = [
            '  <main class="glass">',
            '    <h1 class="title">News</h1>',
            '    <p class="lead">Updates from my work, first shared on LinkedIn.</p>',
            '    <div class="carousel" id="posts">',
            '      <ul class="tiles" tabindex="0" aria-label="LinkedIn posts">',
            *(line for post in posts for line in tile(post)),
            '      </ul>',
            '    </div>',
            '  </main>',
        ]
    else:
        main = [
            '  <main class="glass">',
            '    <h1 class="title">News</h1>',
            '    <p class="soon">Coming soon</p>',
            '  </main>',
        ]
    page = NEWS / "index.html"
    old = page.read_text(encoding="utf-8")
    new, count = re.subn(r"  <main.*</main>", lambda _: "\n".join(main), old, flags=re.S)
    if count != 1:
        raise SystemExit("news/index.html has no <main> to fill in")
    page.write_text(new, encoding="utf-8")


def save(posts):
    """Keeps every post, shows the newest, and drops photos no longer used."""
    posts = sorted(posts, key=lambda post: (post["date"], post["entry"]), reverse=True)
    (NEWS / "posts.json").write_text(json.dumps(posts, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    write_page(posts[:SHOWN])
    used = {post["photo"]["file"] for post in posts if post["photo"]}
    for path in (NEWS / "photos").glob("*.webp"):
        if path.name not in used:
            path.unlink()
    return posts[:SHOWN]


def main():
    parser = argparse.ArgumentParser()
    action = parser.add_mutually_exclusive_group(required=True)
    action.add_argument("--entry", type=Path)
    action.add_argument("--remove", type=int)
    parser.add_argument("--owner", type=int, help="the owner's GitHub account number")
    parser.add_argument("--reply", type=Path)
    args = parser.parse_args()
    if args.entry and not args.owner:
        parser.error("--entry needs --owner")

    posts = json.loads((NEWS / "posts.json").read_text(encoding="utf-8"))
    if args.remove is not None:
        save([post for post in posts if post["entry"] != args.remove])
        return

    entry = json.loads(args.entry.read_text(encoding="utf-8"))
    if (entry.get("user") or {}).get("id") != args.owner:
        print("Ignored: not written by the owner.")
        return
    try:
        post = read_post(entry)
        if post is None:
            known = any(other["entry"] == entry["number"] for other in posts)
            if not known and not looks_like_form(entry["body"]):
                return  # an ordinary issue
            raise Problem("I couldn't read this entry, because the form's headings have changed. They should be, "
                          "in this order: " + ", ".join(f"“### {label}”" for label in LABELS) + ".")
    except Problem as problem:
        reply = f"{problem}\n\nThe News page hasn't changed. Edit this entry to fix it, and I'll try again."
    else:
        shown = save([other for other in posts if other["entry"] != post["entry"]] + [post])
        if post in shown:
            reply = "Done. The tile should appear on [your News page](https://liamswanson.com/news/) within a few minutes."
        else:
            reply = (f"This post is older than the {SHOWN} on [your News page](https://liamswanson.com/news/), so it isn't shown. "
                     "It will appear if a newer one is removed.")
    if args.reply:
        args.reply.write_text(reply + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
