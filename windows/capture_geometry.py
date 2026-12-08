"""Pure geometry for the Windows recorder's capture modes (no Windows APIs, so it is unit-tested on any OS).

Rectangles are dicts in physical screen pixels: {"left", "top", "width", "height"} (the shape mss uses).
"""

MODES = ("screen", "window", "region")
MODE_LABELS = {"screen": "Whole screen", "window": "One app's window", "region": "A part of the screen"}


def contains(rect: dict, x: int, y: int) -> bool:
    return rect["left"] <= x < rect["left"] + rect["width"] and rect["top"] <= y < rect["top"] + rect["height"]


def union(a: dict, b: dict) -> dict:
    left, top = min(a["left"], b["left"]), min(a["top"], b["top"])
    right = max(a["left"] + a["width"], b["left"] + b["width"])
    bottom = max(a["top"] + a["height"], b["top"] + b["height"])
    return {"left": left, "top": top, "width": right - left, "height": bottom - top}


def intersect(a: dict, b: dict) -> dict | None:
    left, top = max(a["left"], b["left"]), max(a["top"], b["top"])
    right = min(a["left"] + a["width"], b["left"] + b["width"])
    bottom = min(a["top"] + a["height"], b["top"] + b["height"])
    if right - left < 1 or bottom - top < 1:
        return None
    return {"left": left, "top": top, "width": right - left, "height": bottom - top}


def from_ltrb(left: int, top: int, right: int, bottom: int) -> dict:
    return {"left": int(left), "top": int(top), "width": int(right - left), "height": int(bottom - top)}


def normalize_drag(x0: int, y0: int, x1: int, y1: int, min_size: int = 40) -> dict | None:
    """A region dragged in any direction. Too small (likely a stray click) gives None."""
    rect = from_ltrb(min(x0, x1), min(y0, y1), max(x0, x1), max(y0, y1))
    return rect if rect["width"] >= min_size and rect["height"] >= min_size else None


def monitor_at(monitors: list[dict], x: int, y: int) -> dict:
    """The monitor containing a point (mss monitors[1:]), or the first one."""
    return next((m for m in monitors if contains(m, x, y)), monitors[0])


def capture_rect(mode: str, x: int, y: int, monitors: list[dict], window: dict | None = None,
                 popup: dict | None = None, region: dict | None = None) -> dict | None:
    """What to photograph for an action at (x, y), or None to ignore the action.

    screen: the monitor under the pointer.
    window: the chosen app's window. A click in one of the app's own popups (menu, dropdown) that sticks out of
            the window widens the picture to include the popup. Clicks elsewhere are ignored.
    region: the dragged region. Clicks outside it are ignored.
    The result is clipped to the desktop so a half-offscreen window still gives a valid picture.
    """
    desktop = monitors[0] if len(monitors) == 1 else _bounds(monitors)
    if mode == "window":
        if not window:
            return None
        if contains(window, x, y):
            rect = window
        elif popup and contains(popup, x, y):
            rect = union(window, popup)
        else:
            return None
    elif mode == "region":
        if not region or not contains(region, x, y):
            return None
        rect = region
    else:
        rect = monitor_at(monitors, x, y)
    return intersect(rect, desktop)


def _bounds(monitors: list[dict]) -> dict:
    out = monitors[0]
    for m in monitors[1:]:
        out = union(out, m)
    return out


def to_local(rect: dict, x: float, y: float) -> tuple[float, float]:
    """Screen point -> point inside the picture."""
    return x - rect["left"], y - rect["top"]


def local_box(rect: dict, box: dict) -> dict:
    """A control's screen rectangle -> {x, y, w, h} inside the picture (what the server draws the highlight with)."""
    return {"x": box["left"] - rect["left"], "y": box["top"] - rect["top"], "w": box["width"], "h": box["height"]}
