"""Screenshot files for a step.

  <id>.jpg     the original upload (never served once anything is blurred)
  <id>.r.jpg   with blurred areas applied (only when the step has some)
  <id>.a.jpg   blurred areas + the click highlight (served when highlight is on)

Everything that leaves the server (share pages, exports, AI, Racky) goes through `served_file`, so blurred
areas are never sent anywhere.
"""
from io import BytesIO
from pathlib import Path

from PIL import Image, ImageFilter

from . import db
from .annotate import annotate


def redacted_path(step_id: str) -> Path:
    return db.SHOTS_DIR / f"{step_id}.r.jpg"


def redact(raw: bytes, boxes: list[dict]) -> bytes:
    """Pixelate then blur each box. Boxes are fractions of the image: {x, y, w, h} in 0..1."""
    img = Image.open(BytesIO(raw)).convert("RGB")
    W, H = img.size
    for b in boxes:
        x0, y0 = max(0, int(b["x"] * W)), max(0, int(b["y"] * H))
        x1, y1 = min(W, int((b["x"] + b["w"]) * W)), min(H, int((b["y"] + b["h"]) * H))
        if x1 - x0 < 2 or y1 - y0 < 2:
            continue
        region = img.crop((x0, y0, x1, y1))
        block = max(8, min(region.size) // 6)
        small = region.resize((max(1, region.width // block), max(1, region.height // block)), Image.BILINEAR)
        region = small.resize(region.size, Image.NEAREST).filter(ImageFilter.GaussianBlur(block / 2))
        img.paste(region, (x0, y0))
    buf = BytesIO()
    img.save(buf, "JPEG", quality=86)
    return buf.getvalue()


def render(step: dict):
    """(Re)build the derived files for a step from its original screenshot."""
    raw_p = db.shot_path(step["id"])
    if not raw_p.exists():
        return
    raw = raw_p.read_bytes()
    r = redacted_path(step["id"])
    boxes = step.get("redactions") or []
    if boxes:
        base = redact(raw, boxes)
        r.write_bytes(base)
    else:
        base = raw
        if r.exists():
            r.unlink()
    ann = annotate(base, step)
    a = db.shot_path(step["id"], True)
    if ann:
        a.write_bytes(ann)
    elif a.exists():
        a.unlink()


def save_upload(step: dict, raw: bytes):
    db.shot_path(step["id"]).write_bytes(raw)
    render(step)


def served_file(step: dict) -> Path | None:
    """The file to show for a step: highlighted if on, always with blurred areas applied."""
    if not step["has_shot"]:
        return None
    a = db.shot_path(step["id"], True)
    if step["highlight"] and a.exists():
        return a
    r = redacted_path(step["id"])
    if r.exists():
        return r
    if step.get("redactions"):
        return None  # never fall back to the unblurred original
    p = db.shot_path(step["id"])
    return p if p.exists() else None
