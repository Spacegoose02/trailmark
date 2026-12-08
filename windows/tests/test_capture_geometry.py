import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(__file__)))
import capture_geometry as geo  # noqa: E402

LEFT = {"left": 0, "top": 0, "width": 1920, "height": 1080}
RIGHT = {"left": 1920, "top": 0, "width": 2560, "height": 1440}
MONS = [LEFT, RIGHT]
APP = {"left": 100, "top": 100, "width": 800, "height": 600}


def test_screen_mode_picks_monitor_under_pointer():
    assert geo.capture_rect("screen", 50, 50, MONS) == LEFT
    assert geo.capture_rect("screen", 2000, 50, MONS) == RIGHT


def test_window_mode_ignores_clicks_elsewhere():
    assert geo.capture_rect("window", 200, 200, MONS, window=APP) == APP
    assert geo.capture_rect("window", 1000, 200, MONS, window=APP) is None
    assert geo.capture_rect("window", 200, 200, MONS, window=None) is None


def test_window_mode_includes_app_popup_that_sticks_out():
    menu = {"left": 850, "top": 300, "width": 200, "height": 400}
    r = geo.capture_rect("window", 900, 650, MONS, window=APP, popup=menu)
    assert r == {"left": 100, "top": 100, "width": 950, "height": 600}


def test_window_partly_offscreen_is_clipped_to_desktop():
    w = {"left": -200, "top": 50, "width": 600, "height": 400}
    assert geo.capture_rect("window", 10, 100, MONS, window=w) == {"left": 0, "top": 50, "width": 400, "height": 400}


def test_window_spanning_two_monitors():
    w = {"left": 1500, "top": 100, "width": 900, "height": 500}
    assert geo.capture_rect("window", 1950, 200, MONS, window=w) == w


def test_region_mode():
    reg = geo.normalize_drag(900, 700, 300, 200)   # dragged up-left
    assert reg == {"left": 300, "top": 200, "width": 600, "height": 500}
    assert geo.capture_rect("region", 400, 300, MONS, region=reg) == reg
    assert geo.capture_rect("region", 100, 100, MONS, region=reg) is None
    assert geo.normalize_drag(10, 10, 20, 20) is None  # stray click


def test_local_coordinates_line_up_with_picture():
    assert geo.to_local(APP, 150, 130) == (50, 30)
    box = geo.local_box(APP, geo.from_ltrb(300, 200, 380, 230))
    assert box == {"x": 200, "y": 100, "w": 80, "h": 30}
