"""Find private text in a screenshot and blur it, before the picture leaves this PC.

Works on words with pixel boxes, wherever they came from (see screen_text.py), so it runs and is tested on any
system. The patterns match the browser extension's and the server's "Find private info".
"""
import re

from PIL import Image, ImageFilter

PATTERNS = [
    re.compile(r"[\w.+-]+@[\w-]+(\.[\w-]+)+"),                         # email
    re.compile(r"\b\d{1,3}(\.\d{1,3}){3}\b"),                          # IP address
    re.compile(r"\b\d{4}[ -]\d{4}[ -]\d{4}[ -]\d{1,4}\b"),             # card or account number
    re.compile(r"\b\d{3}-\d{2}-\d{4}\b"),                              # ID number
    re.compile(r"(?<![\w.])\+?\(?\d{1,4}\)?[ .-]?\(?\d{2,4}\)?[ .-]\d{3,4}[ .-]?\d{3,4}(?![\w.])"),  # phone
    re.compile(r"(?<![\w.])\d{6,}(?![\w.])"),                          # long number
]
PAD = 3


def split_words(setting: str) -> list[str]:
    """The "also blur these" setting: words or names separated by commas or new lines."""
    return [w.strip() for w in re.split(r"[,\n]", setting or "") if len(w.strip()) > 1]


def _spans(text: str, words) -> list[tuple[int, int]]:
    out = [m.span() for rx in PATTERNS for m in rx.finditer(text)]
    for w in words:
        if len(w) > 1:
            out += [m.span() for m in re.finditer(re.escape(w), text, re.IGNORECASE)]
    return out


def is_private(text: str, words=()) -> bool:
    return bool(_spans(text, words))


def find(lines: list[list[dict]], words=()) -> list[tuple[float, float, float, float]]:
    """Boxes (x, y, w, h) in pixels to blur. `lines` is [[{text, x, y, w, h}, ...], ...]."""
    boxes = []
    for line in lines:
        text, spans = "", []
        for w in line:
            text += " " if text else ""
            spans.append((len(text), len(text) + len(w["text"]), w))
            text += w["text"]
        for a, b in _spans(text, words):
            hit = [w for s, e, w in spans if s < b and e > a]
            if hit:
                x0, y0 = min(w["x"] for w in hit), min(w["y"] for w in hit)
                x1, y1 = max(w["x"] + w["w"] for w in hit), max(w["y"] + w["h"] for w in hit)
                boxes.append((x0 - PAD, y0 - PAD, x1 - x0 + 2 * PAD, y1 - y0 + 2 * PAD))
    return boxes


def blur(img: Image.Image, boxes) -> Image.Image:
    """Pixelate, then smooth, each box (the same look as blur on the server)."""
    img = img.copy() if boxes else img
    for x, y, w, h in boxes:
        x0, y0 = max(0, int(x)), max(0, int(y))
        x1, y1 = min(img.width, int(x + w + 1)), min(img.height, int(y + h + 1))
        if x1 - x0 < 2 or y1 - y0 < 2:
            continue
        region = img.crop((x0, y0, x1, y1))
        block = max(8, min(region.size) // 2)
        small = region.resize((max(1, region.width // block), max(1, region.height // block)), Image.BILINEAR)
        img.paste(small.resize(region.size, Image.NEAREST).filter(ImageFilter.GaussianBlur(block / 2)), (x0, y0))
    return img
