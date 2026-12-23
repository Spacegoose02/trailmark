"""Find private information in screenshots so it can be blurred: emails, phone numbers, long ID or account
numbers, IP addresses, what was typed during the recording, colleagues' names, and words the admin lists.

Text is read with Tesseract OCR (installed in the Docker image). Everything runs on the server; nothing is
sent to the AI model. Boxes come back as fractions of the original screenshot, like manual blur boxes.
"""
import csv
import io
import os
import re
import shutil
import subprocess
import tempfile

from PIL import Image

TESSERACT = shutil.which(os.environ.get("TESSERACT_CMD", "tesseract"))
# "true": every new screenshot is checked when it is uploaded and matches are blurred before anyone sees it.
AUTO = os.environ.get("TRAILMARK_AUTO_REDACT", "false").lower() in ("1", "true", "yes")
# Extra words or names to always blur, separated by commas (e.g. customer names, a project code name).
EXTRA_WORDS = [w.strip() for w in os.environ.get("TRAILMARK_REDACT_WORDS", "").split(",") if w.strip()]

PATTERNS = [
    ("email", re.compile(r"[\w.+-]+@[\w-]+(\.[\w-]+)+")),
    ("ip address", re.compile(r"\b\d{1,3}(\.\d{1,3}){3}\b")),
    ("card or account number", re.compile(r"\b\d{4}[ -]\d{4}[ -]\d{4}[ -]\d{1,4}\b")),
    ("ID number", re.compile(r"\b\d{3}-\d{2}-\d{4}\b")),
    ("phone number", re.compile(r"(?<![\w.])\+?\(?\d{1,4}\)?[ .-]?\(?\d{2,4}\)?[ .-]\d{3,4}[ .-]?\d{3,4}(?![\w.])")),
    ("long number", re.compile(r"(?<![\w.])\d{6,}(?![\w.])")),
]


def is_card_number(text: str) -> bool:
    """13 to 19 digits, maybe grouped with spaces or dashes, that pass the check every payment card has (Luhn)."""
    if not re.fullmatch(r"\s*\d(?:[ -]?\d){12,18}\s*", text or ""):
        return False
    digits = [int(c) for c in text if c.isdigit()][::-1]
    return sum(d if i % 2 == 0 else sum(divmod(2 * d, 10)) for i, d in enumerate(digits)) % 10 == 0


def keep_out_of_text(value: str) -> bool:
    """True for a typed value that must not be quoted in step text, whichever recorder sent it."""
    if is_card_number(value):
        return True
    if not AUTO:
        return False
    low = value.lower()
    return any(rx.search(value) for _, rx in PATTERNS) or any(w.lower() in low for w in EXTRA_WORDS)


def available() -> bool:
    return bool(TESSERACT)


def ocr_words(img: Image.Image) -> list[dict]:
    """Words with pixel boxes: [{text, x, y, w, h, line}] in the coordinates of `img`."""
    if not TESSERACT:
        return []
    scale = 2 if img.width < 2000 else 1  # UI text is small; Tesseract reads it better enlarged
    big = img.convert("L").resize((img.width * scale, img.height * scale)) if scale > 1 else img.convert("L")
    with tempfile.NamedTemporaryFile(suffix=".png") as f:
        big.save(f.name)
        out = subprocess.run([TESSERACT, f.name, "stdout", "--psm", "11", "tsv"], capture_output=True, text=True,
                             timeout=120).stdout
    words = []
    for row in csv.DictReader(io.StringIO(out), delimiter="\t", quoting=csv.QUOTE_NONE):
        text = (row.get("text") or "").strip()
        if not text or float(row.get("conf") or -1) < 30:
            continue
        words.append({"text": text, "x": int(row["left"]) / scale, "y": int(row["top"]) / scale,
                      "w": int(row["width"]) / scale, "h": int(row["height"]) / scale,
                      "line": (row["block_num"], row["par_num"], row["line_num"])})
    return words


def typed_values(steps: list[dict]) -> list[str]:
    """Values typed during the recording, as quoted in step text (`like this`)."""
    vals = set()
    for s in steps:
        for v in re.findall(r"`([^`]{3,})`", s.get("text") or ""):
            vals.add(v.strip())
    return [v for v in vals if v]


def find(img: Image.Image, terms: list[str] = ()) -> list[dict]:
    """Boxes to blur, as fractions of `img`: [{x, y, w, h, reason, text}]."""
    words = ocr_words(img)
    lines: dict = {}
    for w in words:
        lines.setdefault(w["line"], []).append(w)
    terms = [t for t in {*(t.strip() for t in terms), *EXTRA_WORDS} if len(t) >= 3]
    found = []
    for ws in lines.values():
        ws.sort(key=lambda w: w["x"])
        text, spans = "", []
        for w in ws:
            if text:
                text += " "
            spans.append((len(text), len(text) + len(w["text"]), w))
            text += w["text"]
        hits = [(m.start(), m.end(), reason) for reason, rx in PATTERNS for m in rx.finditer(text)]
        low = text.lower()
        for t in terms:
            for m in re.finditer(re.escape(t.lower()), low):
                hits.append((m.start(), m.end(), "typed value or listed word"))
        for a, b, reason in hits:
            hit = [w for (s, e, w) in spans if s < b and e > a]
            if hit:
                found.append({"x": min(w["x"] for w in hit), "y": min(w["y"] for w in hit),
                              "x2": max(w["x"] + w["w"] for w in hit), "y2": max(w["y"] + w["h"] for w in hit),
                              "reason": reason, "text": text[a:b]})
    W, H = img.size
    out = []
    for f in found:
        pad = 4
        box = {"x": max(0.0, (f["x"] - pad) / W), "y": max(0.0, (f["y"] - pad) / H),
               "w": min(1.0, (f["x2"] - f["x"] + 2 * pad) / W), "h": min(1.0, (f["y2"] - f["y"] + 2 * pad) / H),
               "reason": f["reason"], "text": f["text"]}
        if not any(_covered(box, o) for o in out):
            out.append(box)
    return out


def _covered(a: dict, b: dict) -> bool:
    """True when box a lies (almost) entirely inside box b."""
    ix = max(0.0, min(a["x"] + a["w"], b["x"] + b["w"]) - max(a["x"], b["x"]))
    iy = max(0.0, min(a["y"] + a["h"], b["y"] + b["h"]) - max(a["y"], b["y"]))
    area = a["w"] * a["h"]
    return area > 0 and ix * iy / area > 0.8


def new_boxes(found: list[dict], existing: list[dict]) -> list[dict]:
    """Suggestions not already blurred."""
    return [f for f in found if not any(_covered(f, e) for e in existing)]
