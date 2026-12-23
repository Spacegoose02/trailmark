"""Read the words in a screenshot with the text recognition built into Windows 10 and 11 (Windows.Media.Ocr).

It runs on this PC and nothing is sent anywhere. It needs the text recognition part of at least one of the person's
Windows languages, which Windows installs along with the language.
"""
from concurrent.futures import ThreadPoolExecutor

from PIL import Image

try:
    from winrt.windows.graphics.imaging import BitmapPixelFormat, SoftwareBitmap
    from winrt.windows.media.ocr import OcrEngine
except Exception:  # not Windows, or a Windows without it
    OcrEngine = None

HELP = ("Not available on this PC: Windows has no text recognition for your language.\n"
        "Add it in Windows Settings > Time & language > Language & region.")
# Windows refuses to wait for a result on a thread that shows windows or uses UI Automation, so reading has its own.
_reader = ThreadPoolExecutor(1, thread_name_prefix="screen-text")
OVERLAP = 120  # pixels shared by neighbouring tiles, so a line on the seam is read whole in one of them


def _engine():
    if OcrEngine is None:
        return None
    engine = OcrEngine.try_create_from_user_profile_languages()
    if engine is None:  # none of the person's languages has it: any installed one still reads digits and emails
        langs = list(OcrEngine.available_recognizer_languages)
        engine = OcrEngine.try_create_from_language(langs[0]) if langs else None
    return engine


def available() -> bool:
    try:
        return _engine() is not None
    except Exception:
        return False


def tiles(width: int, height: int, limit: int) -> list[tuple[int, int, int, int]]:
    """Cut a picture into (left, top, right, bottom) pieces no larger than `limit`, overlapping a little."""
    def cuts(size):
        if size <= limit:
            return [(0, size)]
        step, out, a = limit - OVERLAP, [], 0
        while a + limit < size:
            out.append((a, a + limit))
            a += step
        return out + [(size - limit, size)]
    return [(x0, y0, x1, y1) for y0, y1 in cuts(height) for x0, x1 in cuts(width)]


def read(img: Image.Image) -> list[list[dict]]:
    """Lines of words with pixel boxes: [[{text, x, y, w, h}, ...], ...]. Raises if the picture can't be read.
    Can be called from any thread."""
    return _reader.submit(_read, img).result()


def _read(img: Image.Image) -> list[list[dict]]:
    engine = _engine()
    if engine is None:
        raise RuntimeError("Windows text recognition isn't available")
    limit = OcrEngine.max_image_dimension
    scale = 2 if max(img.size) * 2 <= min(limit, 4096) else 1  # small text reads better enlarged
    big = img.resize((img.width * scale, img.height * scale), Image.BICUBIC) if scale > 1 else img
    lines = []
    for x0, y0, x1, y1 in tiles(big.width, big.height, limit):
        part = big.crop((x0, y0, x1, y1)).convert("RGBA")
        bitmap = SoftwareBitmap.create_copy_from_buffer(part.tobytes("raw", "BGRA"), BitmapPixelFormat.BGRA8,
                                                        part.width, part.height)
        for line in engine.recognize_async(bitmap).get().lines:
            words = []
            for w in line.words:
                r = w.bounding_rect
                words.append({"text": w.text, "x": (r.x + x0) / scale, "y": (r.y + y0) / scale,
                              "w": r.width / scale, "h": r.height / scale})
            lines.append(words)
    return lines
