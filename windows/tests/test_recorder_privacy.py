"""What the recorder sends: blurred pictures, no private values in the text, and no picture it couldn't check."""
import io
import os
import sys
from unittest import mock

import pytest
from PIL import Image

sys.path.insert(0, os.path.dirname(os.path.dirname(__file__)))
if sys.platform != "win32":  # these libraries only load on Windows; nothing here calls them
    for name in ("mss", "requests", "uiautomation", "pynput", "pystray", "winapi"):
        sys.modules.setdefault(name, mock.MagicMock())
import private_text  # noqa: E402
import trailmark_recorder as t  # noqa: E402

FIELD = {"label": "Card number", "rect": {"x": 20, "y": 20, "w": 100, "h": 30}}
NOISE = Image.effect_noise((400, 200), 90).convert("RGB")


class Server:
    def __init__(self):
        self.sent = []

    def create_guide(self, title, library):
        return {"id": "g1"}

    def add_step(self, gid, ev, jpeg):
        self.sent.append((ev, Image.open(io.BytesIO(jpeg)).convert("RGB") if jpeg else None))


@pytest.fixture()
def rec(monkeypatch):
    monkeypatch.setattr(t.mouse, "Listener", mock.MagicMock())
    monkeypatch.setattr(t.keyboard, "Listener", mock.MagicMock())
    monkeypatch.setattr(t.uia, "UIAutomationInitializerInThread", mock.MagicMock())
    monkeypatch.setattr(t.screen_text, "available", lambda: True)
    monkeypatch.setattr(t.screen_text, "read", lambda img: [[{"text": "555-0101-2222", "x": 200, "y": 100, "w": 90, "h": 16}]])
    r = t.Recorder(dict(t.DEFAULTS), lambda m: None)
    r.server = Server()
    monkeypatch.setattr(r, "_rect_for", lambda x, y: {"left": 0, "top": 0, "width": 400, "height": 200})
    monkeypatch.setattr(r, "_grab", lambda area: NOISE.copy())
    return r


def type_text(r, value, target=FIELD):
    r.typing = {"target": dict(target), "window": "Shop", "proc": "shop", "chars": list(value), "x": 50, "y": 30}
    r._flush_typing()


def smooth(img, box):
    """Blurred noise has far less contrast than the original."""
    lo, hi = img.crop(box).convert("L").getextrema()
    return hi - lo < 120


def test_found_text_is_blurred_before_upload(rec):
    rec.start("T")
    type_text(rec, "hello")
    rec.stop()
    (ev, img), = rec.server.sent
    assert ev["value"] == "hello"
    assert smooth(img, (205, 104, 285, 112)) and not smooth(img, (20, 20, 120, 50))


def test_private_value_stays_out_of_the_text(rec):
    rec.start("T")
    type_text(rec, "4111 1111 1111 1111")
    rec.stop()
    ev, img = rec.server.sent[0]
    assert "value" not in ev and smooth(img, (25, 25, 115, 45))  # the field is hidden even if it can't be read


def test_typed_values_are_hidden_everywhere_when_the_setting_is_off(rec, monkeypatch):
    rec.cfg["record_typed_values"] = False
    monkeypatch.setattr(t.screen_text, "read", lambda img: [[{"text": "Project", "x": 200, "y": 100, "w": 90, "h": 16}]])
    rec.start("T")
    type_text(rec, "project")
    rec._queue({"kind": "click", "target": {}}, NOISE.copy())
    rec.stop()
    (ev, first), (_, later) = rec.server.sent
    assert "value" not in ev and smooth(first, (25, 25, 115, 45))
    assert smooth(later, (205, 104, 285, 112)) and not smooth(later, (20, 20, 120, 50))


def test_a_picture_that_cannot_be_checked_is_left_out(rec, monkeypatch):
    monkeypatch.setattr(t.screen_text, "read", mock.Mock(side_effect=RuntimeError("no")))
    rec.start("T")
    type_text(rec, "hello")
    rec.stop()
    (ev, img), = rec.server.sent
    assert ev["value"] == "hello" and img is None and rec.unchecked == 1


def test_setting_off_sends_the_picture_as_it_is(rec, monkeypatch):
    rec.cfg["blur_before_capture"] = False
    find = mock.Mock(side_effect=private_text.find)
    monkeypatch.setattr(t.private_text, "find", find)
    rec.start("T")
    type_text(rec, "4111 1111 1111 1111")
    rec.stop()
    ev, img = rec.server.sent[0]
    assert ev["value"].startswith("4111") and not smooth(img, (205, 104, 285, 112)) and not find.called
