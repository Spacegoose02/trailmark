"""Screenshot files for a step.

  <id>.jpg     the original upload (never served once anything is blurred)
  <id>.r.jpg   blurred areas, drawn arrows/boxes/labels and the crop applied (only when the step has any)
  <id>.a.jpg   the same plus the click highlight (served when highlight is on)

Everything that leaves the server (share pages, exports, AI, Racky) goes through `served_file`, so blurred
areas are never sent anywhere.
"""
from io import BytesIO
from pathlib import Path

from PIL import Image, ImageFilter

from . import db
from .annotate import annotate, apply_crop, draw_shapes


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


def _jpeg(img: Image.Image) -> bytes:
    buf = BytesIO()
    img.convert("RGB").save(buf, "JPEG", quality=86)
    return buf.getvalue()


def _finish(raw: bytes, step: dict) -> bytes:
    """Drawn shapes, then the crop, on top of an already blurred (and maybe highlighted) picture."""
    img = Image.open(BytesIO(raw))
    return _jpeg(apply_crop(draw_shapes(img, step.get("annotations") or []), step.get("crop")))


def render(step: dict):
    """(Re)build the derived files for a step from its original screenshot.

    Order: blur, click highlight, drawn shapes, crop. Blur comes first so nothing drawn on top hides a
    leak, and crop comes last so the coordinates of everything else stay relative to the original."""
    raw_p = db.shot_path(step["id"])
    if not raw_p.exists():
        return
    raw = raw_p.read_bytes()
    r = redacted_path(step["id"])
    boxes = step.get("redactions") or []
    extras = bool(step.get("annotations") or step.get("crop"))
    base = redact(raw, boxes) if boxes else raw
    if boxes or extras:
        r.write_bytes(_finish(base, step) if extras else base)
    elif r.exists():
        r.unlink()
    ann = annotate(base, step)
    a = db.shot_path(step["id"], True)
    if ann:
        a.write_bytes(_finish(ann, step) if extras else ann)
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
