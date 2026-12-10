"""Draw the click highlight onto a screenshot with Pillow."""
import math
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
    drop = (step.get("target") or {}).get("drop") if step.get("kind") == "drag" else None
    if drop and drop.get("x") is not None and drop.get("y") is not None:
        # A drag: an arrow from where it was picked up to where it was let go.
        dx, dy = drop["x"] * scale, drop["y"] * scale
        w = max(3, int(4 * scale))
        d.line([cx, cy, dx, dy], fill=ACCENT + (255,), width=w)
        ang = math.atan2(dy - cy, dx - cx)
        head = 16 * scale
        d.polygon([(dx, dy), (dx - head * math.cos(ang - 0.45), dy - head * math.sin(ang - 0.45)),
                   (dx - head * math.cos(ang + 0.45), dy - head * math.sin(ang + 0.45))], fill=ACCENT + (255,))

    out = Image.alpha_composite(img.convert("RGBA"), overlay).convert("RGB")
    buf = BytesIO()
    out.save(buf, "JPEG", quality=86)
    return buf.getvalue()


# ---------- Shapes people draw in the editor: arrows, boxes, text labels ----------

COLORS = {"orange": ACCENT, "red": (217, 45, 32), "blue": (36, 99, 235), "green": (22, 163, 74),
          "black": (29, 35, 51)}


def _font(size: int):
    from PIL import ImageFont
    for name in ("DejaVuSans-Bold.ttf", "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf", "arialbd.ttf"):
        try:
            return ImageFont.truetype(name, size)
        except OSError:
            continue
    return ImageFont.load_default(size)


def draw_shapes(img: Image.Image, shapes: list[dict]) -> Image.Image:
    """Draw arrows, boxes and text labels. Coordinates are fractions of the (uncropped) image."""
    if not shapes:
        return img
    import math
    img = img.convert("RGB")
    W, H = img.size
    unit = max(W, H) / 1000  # line widths and text scale with the screenshot
    d = ImageDraw.Draw(img)
    for s in shapes:
        col = COLORS.get(s.get("color"), ACCENT)
        t = s.get("type")
        if t == "box":
            x0, y0 = s["x"] * W, s["y"] * H
            d.rounded_rectangle([x0, y0, x0 + s["w"] * W, y0 + s["h"] * H], radius=6 * unit, outline=col,
                                width=max(2, int(4 * unit)))
        elif t == "arrow":
            x1, y1, x2, y2 = s["x1"] * W, s["y1"] * H, s["x2"] * W, s["y2"] * H
            width = max(3, int(5 * unit))
            ang = math.atan2(y2 - y1, x2 - x1)
            head = 22 * unit
            # stop the shaft inside the head so the tip stays sharp
            sx, sy = x2 - math.cos(ang) * head * 0.8, y2 - math.sin(ang) * head * 0.8
            d.line([x1, y1, sx, sy], fill=col, width=width)
            pts = [(x2, y2), (x2 - head * math.cos(ang - 0.45), y2 - head * math.sin(ang - 0.45)),
                   (x2 - head * math.cos(ang + 0.45), y2 - head * math.sin(ang + 0.45))]
            d.polygon(pts, fill=col)
        elif t == "text" and s.get("text"):
            font = _font(max(12, int(22 * unit)))
            x, y = s["x"] * W, s["y"] * H
            text = str(s["text"])[:200]
            pad = 7 * unit
            l, t_, r, b = d.textbbox((x, y), text, font=font)
            if r + pad > W:  # keep labels inside the picture
                x = max(pad, x - (r + pad - W))
                l, t_, r, b = d.textbbox((x, y), text, font=font)
            d.rounded_rectangle([l - pad, t_ - pad, r + pad, b + pad], radius=6 * unit, fill=col)
            d.text((x, y), text, font=font, fill=(255, 255, 255))
    return img


def apply_crop(img: Image.Image, crop: dict | None) -> Image.Image:
    if not crop:
        return img
    W, H = img.size
    box = (int(crop["x"] * W), int(crop["y"] * H), int((crop["x"] + crop["w"]) * W), int((crop["y"] + crop["h"]) * H))
    if box[2] - box[0] < 8 or box[3] - box[1] < 8:
        return img
    return img.crop(box)
