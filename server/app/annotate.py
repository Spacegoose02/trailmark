"""Draw the click highlight onto a screenshot with Pillow."""
from io import BytesIO
from PIL import Image, ImageDraw, ImageFilter

ACCENT = (242, 92, 42)


def annotate(raw: bytes, step: dict) -> bytes | None:
    """Return an annotated JPEG, or None if the step has nothing to highlight."""
    if step.get("click_x") is None or not step.get("vw"):
        return None
    img = Image.open(BytesIO(raw)).convert("RGB")
    W, H = img.size
    scale = W / float(step["vw"])
    cx, cy = step["click_x"] * scale, step["click_y"] * scale
    rect = (step.get("target") or {}).get("rect")

    overlay = Image.new("RGBA", img.size, (0, 0, 0, 0))
    d = ImageDraw.Draw(overlay)
    box = None
    if rect and rect.get("w") and rect.get("h"):
        pad = 6 * scale
        box = [rect["x"] * scale - pad, rect["y"] * scale - pad,
               (rect["x"] + rect["w"]) * scale + pad, (rect["y"] + rect["h"]) * scale + pad]
        # Skip the box for huge targets (whole panels): it would just dim nothing.
        if (box[2] - box[0]) * (box[3] - box[1]) > 0.5 * W * H:
            box = None
    if box:
        mask = Image.new("L", img.size, 60)
        ImageDraw.Draw(mask).rounded_rectangle(box, radius=8 * scale, fill=0)
        dim = Image.new("RGBA", img.size, (15, 18, 30, 255))
        dim.putalpha(mask)
        overlay = Image.alpha_composite(overlay, dim)
        d = ImageDraw.Draw(overlay)
        d.rounded_rectangle(box, radius=8 * scale, outline=ACCENT + (255,), width=max(2, int(3 * scale)))
    r = 16 * scale
    d.ellipse([cx - r, cy - r, cx + r, cy + r], fill=ACCENT + (90,), outline=ACCENT + (255,), width=max(2, int(3 * scale)))
    d.ellipse([cx - 4 * scale, cy - 4 * scale, cx + 4 * scale, cy + 4 * scale], fill=ACCENT + (255,))

    out = Image.alpha_composite(img.convert("RGBA"), overlay).convert("RGB")
    buf = BytesIO()
    out.save(buf, "JPEG", quality=86)
    return buf.getvalue()
