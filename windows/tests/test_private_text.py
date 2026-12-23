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


@pytest.mark.skipif(not screen_text.available(), reason="needs Windows text recognition")
def test_windows_reads_and_blurs_a_real_picture():
    img = Image.new("RGB", (1000, 300), "white")
    d = ImageDraw.Draw(img)
    font = ImageFont.truetype("segoeui.ttf", 18)
    d.text((40, 40), "Account settings", font=font, fill="black")
    d.text((40, 120), "jane.doe@example.com", font=font, fill="black")
    d.text((40, 200), "Card 4111 1111 1111 1111", font=font, fill="black")
    boxes = pt.find(screen_text.read(img))
    covers = lambda px, py: any(x <= px <= x + w and y <= py <= y + h for x, y, w, h in boxes)  # noqa: E731
    assert covers(100, 132) and covers(150, 212) and not covers(80, 52)
    after = " ".join(w["text"] for ln in screen_text.read(pt.blur(img, boxes)) for w in ln)
    assert "Account" in after and "example" not in after and "4111" not in after


@pytest.mark.skipif(not screen_text.available(), reason="needs Windows text recognition")
def test_windows_reads_on_a_worker_thread():
    # The recorder reads pictures on its own thread, which nothing has prepared for Windows calls.
    from concurrent.futures import ThreadPoolExecutor
    with ThreadPoolExecutor(1) as pool:
        assert pool.submit(screen_text.read, Image.new("RGB", (300, 200), "white")).result(60) == []
