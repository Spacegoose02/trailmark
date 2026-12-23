import os, sys
import pytest
from PIL import Image, ImageDraw, ImageFont, ImageOps
sys.path.insert(0, os.path.dirname(os.path.dirname(__file__)))
import screen_text
@pytest.mark.skipif(not screen_text.available(), reason="Windows only")
def test_compare(monkeypatch):
    out = []
    monkeypatch.setattr(screen_text, "_engine", lambda e=screen_text._engine(): e)
    real = screen_text.OcrEngine.max_image_dimension
    def run(img):
        monkeypatch.setattr(screen_text, "tiles", lambda w, h, l: [(0, 0, w, h)])
        big = Image.new(img.mode, (max(img.width, 2100), img.height), img.getpixel((0, 0))); big.paste(img)  # no doubling
        return [" ".join(w["text"] for w in l) for l in screen_text.read(big)]
    for size in (14, 16, 20):
        for text in ("Value: 4111 1111 1111 1111", "4111 1111 1111 1111", "4111111111111111", "1111 1111", "Invoice 1711 1111 paid"):
            img = Image.new("RGB", (700, 160), "white"); d = ImageDraw.Draw(img)
            f = ImageFont.truetype("segoeui.ttf", size)
            d.text((40, 20), "Account settings", font=f, fill="black"); d.text((40, 70), text, font=f, fill="black")
            crop = img.crop((30, 62, 450, 105))
            for name, i in {"x1": img, "x1.5": img.resize((1050, 240), 3), "x2": img.resize((1400, 320), 3), "x3": img.resize((2100, 480), 3),
                            "x4": img.resize((2800, 640), 3), "inv2": ImageOps.invert(img.resize((1400, 320), 3)), "wide2": img.resize((2100, 320), 3),
                            "crop2": crop.resize((840, 86), 3), "crop3": crop.resize((1260, 129), 3)}.items():
                out.append(f"{size} {text!r} {name}: {run(i)}")
    raise AssertionError("COMPARE\n" + "\n".join(out))
