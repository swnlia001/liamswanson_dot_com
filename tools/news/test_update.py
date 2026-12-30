"""Tests for update.py. They use a temporary copy of the News page.

    python3 -m venv /tmp/news
    /tmp/news/bin/pip install pillow==13.0.0
    /tmp/news/bin/python tools/news/test_update.py
"""

import io
import json
import shutil
import sys
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from datetime import date
from pathlib import Path
from unittest import mock

sys.dont_write_bytecode = True  # keeps the repository clean

from PIL import Image

import update

OWNER = 77
PAGE = update.NEWS / "index.html"
LINK = "https://www.linkedin.com/posts/liam_x-activity-7-abcd"


def body(text="We opened a lab. It was great.", link=LINK, photo="", alt="", title="", day=""):
    """An entry as GitHub's form writes it."""
    values = [f"```text\n{text}\n```", link, photo, alt, title, day]
    return "\n\n".join(f"### {label}\n\n{value or '_No response_'}" for label, value in zip(update.LABELS, values))


def upload(number):
    return f"https://github.com/user-attachments/assets/11111111-2222-3333-4444-{number:012}"


def picture(size=(600, 400), form="JPEG", mode="RGB", **options):
    data = io.BytesIO()
    Image.new(mode, size, (200, 60, 60, 120)[:len(mode)]).save(data, form, **options)
    return data.getvalue()


class NewsTest(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.news = Path(folder.name) / "news"
        self.news.mkdir()
        shutil.copy(PAGE, self.news)
        self.uploads = {}
        for name, value in (("NEWS", self.news), ("download", self.uploads.__getitem__)):
            patch = mock.patch.object(update, name, value)
            patch.start()
            self.addCleanup(patch.stop)
        update.save([])  # start without any posts
        self.empty = self.page()

    def command(self, *arguments):
        with mock.patch.object(sys, "argv", ["update.py", *map(str, arguments)]), redirect_stdout(io.StringIO()):
            update.main()

    def send(self, number, text, **changes):
        """Runs the updater on an entry and returns its reply, if any."""
        entry = {"number": number, "body": text, "created_at": "2026-03-14T10:00:00Z", "user": {"id": OWNER}} | changes
        source, reply = self.news.parent / "entry.json", self.news.parent / "reply.md"
        source.write_text(json.dumps(entry), encoding="utf-8")
        reply.unlink(missing_ok=True)
        self.command("--entry", source, "--owner", OWNER, "--reply", reply)
        return reply.read_text(encoding="utf-8") if reply.exists() else None

    def remove(self, number):
        self.command("--remove", number)

    def page(self):
        return (self.news / "index.html").read_text(encoding="utf-8")

    def posts(self):
        return {post["entry"]: post for post in json.loads((self.news / "posts.json").read_text(encoding="utf-8"))}

    def photos(self):
        return {path.name for path in (self.news / "photos").glob("*")}

    def state(self):
        return self.page(), self.posts(), self.photos()

    def assert_refused(self, number, text, because):
        before = self.state()
        reply = self.send(number, text)
        self.assertIn(because, reply)
        self.assertIn("hasn't changed", reply)
        self.assertEqual(self.state(), before)

    def assert_ignored(self, number, text, **changes):
        before = self.state()
        self.assertIsNone(self.send(number, text, **changes))
        self.assertEqual(self.state(), before)


class Entries(NewsTest):
    def test_text_only(self):
        self.assertTrue(self.send(2, body(link=LINK + "?utm_source=share&rcm=1")).startswith("Done"))
        self.assertEqual(self.posts()[2], {"entry": 2, "date": "2026-03-14", "title": "We opened a lab",
                                           "text": "It was great.", "link": LINK, "photo": None})
        self.assertIn("We opened a lab", self.page())
        self.assertNotIn("has-photo", self.page())

    def test_ordinary_issues_are_ignored(self):
        for text in ("Hello there", "### Title\n\nA bug", "", None):
            with self.subTest(text):
                self.assert_ignored(1, text)

    def test_only_the_owner(self):
        strangers = {"stranger": {"id": 5, "login": "someone"}, "look-alike name": {"id": 5, "login": "swnlia001"},
                     "number as text": {"id": str(OWNER)}, "no author": None, "empty author": {}}
        for name, user in strangers.items():
            with self.subTest(name):
                self.assert_ignored(8, body(), user=user)

    def test_owner_is_required(self):
        with self.assertRaises(SystemExit) as stop, redirect_stderr(io.StringIO()):
            self.command("--entry", "entry.json")
        self.assertEqual(stop.exception.code, 2)

    def test_code_is_shown_as_text(self):
        text = ('<script>alert(1)</script> </main> & "quotes" $(rm -rf /) `id` ${{ github.token }}\n'
                "### Link to the post\n\nhttps://evil.example\n\n```\nmore")
        self.assertTrue(self.send(5, body(text=text)).startswith("Done"))
        self.assertNotIn("<script>alert", self.page())
        self.assertIn("&lt;script&gt;", self.page())
        self.assertEqual(self.page().count("</main>"), 1)
        self.assertEqual(self.posts()[5]["link"], LINK)

    def test_bad_links(self):
        for link in ("https://evil.example/linkedin.com", "https://linkedin.com.evil.example/x",
                     "https://www.linkedin.com@evil.example/x", "javascript:alert(1)",
                     "http://www.linkedin.com/posts/x", "https://www.linkedin.com/",
                     "https://www.linkedin.com:99/x", "https://[x", LINK + '" onclick="y'):
            with self.subTest(link):
                self.assert_refused(6, body(link=link), "The link should start with")

    def test_editing_replaces_the_tile(self):
        self.send(2, body())
        self.send(2, body(text="We opened two labs. Yes."))
        self.assertEqual([post["title"] for post in self.posts().values()], ["We opened two labs"])
        self.assertNotIn("We opened a lab", self.page())

    def test_changed_headings_are_explained(self):
        broken = body().replace("### Date", "### When")
        self.assert_refused(2, broken, "headings have changed")  # new entry
        self.send(2, body())
        self.assert_refused(2, broken, "headings have changed")  # existing tile
        self.assert_refused(2, "All gone", "headings have changed")
        self.assert_refused(2, None, "headings have changed")


class Order(NewsTest):
    def add(self, *days):
        for day in days:
            self.uploads[upload(day)] = picture()
            self.send(day, body(text=f"Post {day} is here now. Text.", photo=upload(day), day=f"{day} May 2026"))

    def shown(self):
        return [day for day in range(31, 0, -1) if f"Post {day} is here now" in self.page()]

    def test_eight_newest_first(self):
        self.add(12, 10, 15, 11, 18, 13, 17, 14, 16)
        self.assertEqual(self.shown(), [18, 17, 16, 15, 14, 13, 12, 11])
        self.assertEqual(self.page().count('<li class="tile'), 8)
        places = [self.page().index(f"<h2>Post {day} ") for day in self.shown()]
        self.assertEqual(places, sorted(places))

    def test_deleting_brings_back_the_next(self):
        self.add(*range(10, 20))
        self.remove(19)
        self.assertEqual(self.shown(), [18, 17, 16, 15, 14, 13, 12, 11])
        self.remove(15)
        self.assertEqual(self.shown(), [18, 17, 16, 14, 13, 12, 11, 10])
        self.assertIn(f'/news/photos/{self.posts()[10]["photo"]["file"]}', self.page())

    def test_older_post_is_explained(self):
        self.add(*range(10, 18))
        page = self.page()
        reply = self.send(99, body(day="2020-01-01"))
        self.assertIn("older than the 8", reply)
        self.assertIn("will appear if a newer one is removed", reply)
        self.assertEqual(self.page(), page)

    def test_deleting_removes_everything(self):
        self.add(*range(10, 20))
        self.assertEqual(self.photos(), {post["photo"]["file"] for post in self.posts().values()})
        self.assertEqual(len(self.photos()), 10)
        for day in range(10, 20):
            self.remove(day)
        self.assertEqual(self.state(), (self.empty, {}, set()))


class Photos(NewsTest):
    def test_turned_small_and_without_hidden_details(self):
        details = Image.Exif()
        details[0x0112] = 6  # held sideways
        details[0x010F] = "SecretCam"
        details.get_ifd(0x8825).update({1: "N", 2: (51.0, 30.0, 0.0)})  # location
        self.uploads[upload(1)] = picture((4000, 3000), exif=details)
        self.send(3, body(photo=f'<img width="4000" height="3000" alt="Image" src="{upload(1)}" />',
                          alt='Team "photo" <b>', title="Our team", day="1st April 2026"))
        post = self.posts()[3]
        path = self.news / "photos" / post["photo"]["file"]
        with Image.open(path) as image:
            self.assertEqual(image.size, (900, 1200))
            self.assertFalse(image.getexif())
        for detail in (b"SecretCam", b"EXIF"):
            self.assertNotIn(detail, path.read_bytes())
        self.assertIn('alt="Team &quot;photo&quot; &lt;b&gt;"', self.page())
        self.assertEqual((post["date"], post["title"], post["text"]),
                         ("2026-04-01", "Our team", "We opened a lab. It was great."))

    def test_see_through_png(self):
        self.uploads[upload(2)] = picture(form="PNG", mode="RGBA")
        self.send(4, body(photo=f"![x.png]({upload(2)})"))
        with Image.open(self.news / "photos" / self.posts()[4]["photo"]["file"]) as image:
            self.assertEqual(image.mode, "RGB")

    def test_refused(self):
        self.uploads[upload(3)] = b"not an image"
        for photo, because in (("https://evil.example/x.jpg", "couldn't find the photo"),
                               ("![Uploading x.jpg…]()", "couldn't find the photo"),
                               (upload(3), "couldn't open the photo")):
            with self.subTest(photo):
                self.assert_refused(6, body(photo=photo), because)

    def test_enormous(self):
        self.uploads[upload(4)] = picture()
        with mock.patch.object(Image, "MAX_IMAGE_PIXELS", 1000):
            self.assert_refused(6, body(photo=upload(4)), "couldn't open the photo")

    def test_new_photo_replaces_the_old(self):
        for number in (1, 2):
            self.uploads[upload(number)] = picture()
            self.send(3, body(photo=upload(number)))
            self.assertEqual(self.photos(), {self.posts()[3]["photo"]["file"]})
        self.assert_refused(3, body(photo="junk", title="x"), "couldn't find the photo")


class Text(unittest.TestCase):
    def test_dates(self):
        for value in ("2026-03-14", "14/03/2026", "14 March 2026", "March 14, 2026", "14 Mar 2026", "14th March 2026"):
            with self.subTest(value):
                self.assertEqual(update.read_date(value, None), date(2026, 3, 14))
        for value in ("yesterday", "31/02/2026", "2150-01-01", "1999-01-01"):
            with self.subTest(value), self.assertRaises(update.Problem):
                update.read_date(value, None)

    def test_linkedin_quirks(self):
        text = ("𝗕𝗶𝗴 𝗻𝗲𝘄𝘀 🎉\n\nThanks to hashtag#UCL and all.\n\n"
                "hashtag\n#Cardiology hashtag#Engineering #AI")
        self.assertEqual(update.tidy(text), "Big news 🎉\n\nThanks to #UCL and all.")

    def test_titles(self):
        self.assertEqual(update.split_title("Dr. Smith joined us today. Welcome!"),
                         ("Dr. Smith joined us today", "Welcome!"))
        title, rest = update.split_title("word " * 60)
        self.assertLessEqual(len(title), 81)
        self.assertTrue(title.endswith("…"))
        self.assertEqual(rest, "word " * 60)
        self.assertLessEqual(len(update.shorten("word " * 200, 300)), 301)

    def test_only_tags(self):
        entry = {"number": 7, "body": body(text="#one #two"), "created_at": "2026-03-14T10:00:00Z"}
        with self.assertRaisesRegex(update.Problem, "text is empty"):
            update.read_post(entry)


if __name__ == "__main__":
    unittest.main()
