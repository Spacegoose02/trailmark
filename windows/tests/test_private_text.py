import os
import sys

import pytest
from PIL import Image, ImageChops, ImageDraw, ImageFont

sys.path.insert(0, os.path.dirname(os.path.dirname(__file__)))
import private_text as pt  # noqa: E402
import screen_text  # noqa: E402


def line(text, x=10, y=10, char=8, h=16):
    out = []
    for word in text.split():
        out.append({"text": word, "x": x, "y": y, "w": len(word) * char, "h": h})
        x += (len(word) + 1) * char
    return out


@pytest.mark.parametrize("text", ["jane.doe@example.com", "10.20.30.40", "4111 1111 1111 1111", "123-45-6789",
                                  "+1 (555) 010-1234", "00482913"])
def test_private_text_is_found(text):
    assert pt.is_private(text)
    assert len({b for b in pt.find([line(f"Contact {text} now")])}) >= 1


@pytest.mark.parametrize("text", ["Save changes", "Version 11.2", "Page 3 of 12", "2026-12-23", "Total 1,250.00"])
def test_ordinary_text_is_left_alone(text):
    assert pt.find([line(text)]) == []


def test_box_covers_only_the_private_words():
    (x, y, w, h), = set(pt.find([line("Card 4111 1111 1111 1111 expires soon")]))
    words = line("Card 4111 1111 1111 1111 expires soon")
    assert words[0]["x"] + words[0]["w"] <= x and x + w <= words[5]["x"]
    assert x < words[1]["x"] and y < 10 and y + h > 26


def test_listed_and_typed_words_ignore_case():
    assert pt.split_words("Harbor HR, Jane\nx, ") == ["Harbor HR", "Jane"]
    assert len(pt.find([line("Welcome to harbor hr today")], ["Harbor HR"])) == 1
    assert pt.is_private("ask JANE", ["Jane"]) and not pt.is_private("ask Kim", ["Jane"])


def test_blur_changes_only_the_box():
    img = Image.effect_noise((200, 100), 80).convert("RGB")
    out = pt.blur(img, [(50, 20, 60, 30)])
    left, top, right, bottom = ImageChops.difference(img, out).getbbox()
    assert left >= 50 and top >= 20 and right <= 111 and bottom <= 51
    assert pt.blur(img, []) is img
    pt.blur(img, [(-20, -20, 40, 40), (190, 90, 50, 50), (500, 500, 10, 10)])  # partly or fully outside is fine


def test_tiles_cover_everything_and_overlap():
    assert screen_text.tiles(1920, 1080, 2600) == [(0, 0, 1920, 1080)]
    t = screen_text.tiles(5120, 2160, 2600)
    assert all(x1 - x0 <= 2600 and y1 - y0 <= 2600 for x0, y0, x1, y1 in t)
    assert t[0][0] == 0 and t[-1][2] == 5120
    assert all(b[0] <= a[2] - screen_text.OVERLAP for a, b in zip(t, t[1:]))


@pytest.mark.parametrize("read", ["4111 llll 1111 1111", "4111 1 1 1 1 1111 1111", "4111111111111111",
                                  "41111111 11111111", "4111-1111-1111-1111", "4111 1111 IIII 1111", "123-4S-6789"])
def test_misread_numbers_are_still_found(read):
    boxes = pt.find([line(f"Card {read} ok")])
    words = line(f"Card {read} ok")[1:-1]
    assert min(b[0] for b in boxes) < words[0]["x"]
    assert max(b[0] + b[2] for b in boxes) > words[-1]["x"] + words[-1]["w"]


@pytest.mark.parametrize("text", ["Bill Sold 2026", "Is it so", "1 2 3 4 5 6 7 8 9 10 11 12 13", "SLOB ZOO"])
def test_words_that_look_like_digits_are_left_alone(text):
    assert pt.find([line(text)]) == []


# Not here: "4111 1111 1111 1111". Windows returns nothing at all for a line with several 1s in a row, at any size
# or contrast, so only the field it is typed into can be hidden (test_recorder_privacy.py). See docs/windows-app.md.
SECRETS = ["jane.doe@example.com", "4539 1488 0343 6467", "5500 0000 0000 0004", "4242 4242 4242 4242",
           "+1 555 010 1234", "123-45-6789", "192.168.10.24", "00482913"]


@pytest.mark.skipif(not screen_text.available(), reason="needs Windows text recognition")
@pytest.mark.parametrize("size,ink,paper", [(16, "black", "white"), (20, "black", "white"), (16, "white", "#202020")])
def test_windows_reads_and_blurs_a_real_picture(size, ink, paper):
    img = Image.new("RGB", (1000, 60 * len(SECRETS) + 60), paper)
    d = ImageDraw.Draw(img)
    font = ImageFont.truetype("segoeui.ttf", size)
    d.text((40, 20), "Account settings", font=font, fill=ink)
    where = {}
    for i, secret in enumerate(SECRETS):
        at = (40 + d.textlength("Value: ", font=font), 80 + i * 60)
        d.text((40, at[1]), "Value: " + secret, font=font, fill=ink)
        where[secret] = d.textbbox(at, secret, font=font)
    lines = screen_text.read(img)
    boxes = pt.find(lines)

    def covered(x0, y0, x1, y1):
        """Every part along the middle of the text is under some box."""
        y = (y0 + y1) / 2
        return all(any(x <= px <= x + w and y_ <= y <= y_ + h for x, y_, w, h in boxes)
                   for px in range(int(x0) + 3, int(x1) - 3, 4))
    missed = [s for s, box in where.items() if not covered(*box)]
    assert not missed, "Windows read: " + repr([" ".join(w["text"] for w in ln) for ln in lines])
    assert not any(y < 50 for _, y, _, _ in boxes)  # the heading stays readable


@pytest.mark.skipif(not screen_text.available(), reason="needs Windows text recognition")
def test_windows_reads_on_a_worker_thread():
    # The recorder reads pictures on its own thread, which nothing has prepared for Windows calls.
    from concurrent.futures import ThreadPoolExecutor
    with ThreadPoolExecutor(1) as pool:
        assert pool.submit(screen_text.read, Image.new("RGB", (300, 200), "white")).result(60) == []
