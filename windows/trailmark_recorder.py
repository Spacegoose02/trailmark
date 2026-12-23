"""Trailmark Windows recorder.

Sits in the system tray. While recording, every click (and the text you type) in any
Windows program becomes a step: a screenshot of that monitor, the name of the control
you clicked (read through Windows UI Automation), and the window it was in. Steps are
uploaded to your Trailmark server, which writes the step text and hosts the guide.

Hotkey: Ctrl+Alt+R starts or stops a recording. Ctrl+Alt+P pauses.
"""
import ctypes
import io
import json
import os
import queue
import sys
import threading
import time
import webbrowser
from pathlib import Path

# Physical pixel coordinates everywhere (must run before any UI library loads).
try:
    ctypes.windll.shcore.SetProcessDpiAwareness(2)
except Exception:
    pass

import mss
import requests
import uiautomation as uia
from PIL import Image, ImageDraw
from pynput import keyboard, mouse
import pystray

import capture_geometry as geo
import private_text
import screen_text
import typing_rules
import winapi as win

APP = "Trailmark"
CONFIG_DIR = Path(os.environ.get("APPDATA", Path.home())) / APP
CONFIG_FILE = CONFIG_DIR / "config.json"
DEFAULTS = {"server_url": "http://localhost:8080", "token": "", "user": None, "record_typed_values": True,
            "capture_mode": "screen", "blur_before_capture": True, "blur_words": ""}

ROLE_BY_TYPE = {
    "ButtonControl": "button", "SplitButtonControl": "button", "HyperlinkControl": "link",
    "EditControl": "field", "ComboBoxControl": "field", "DocumentControl": "field",
    "CheckBoxControl": "checkbox", "RadioButtonControl": "radio", "TabItemControl": "tab",
    "MenuItemControl": "menuitem", "ListItemControl": "item", "TreeItemControl": "item",
    "DataItemControl": "item",
}
FIELD_TYPES = {"EditControl", "ComboBoxControl", "DocumentControl"}


def process_name(pid: int) -> str:
    """Executable name (without .exe) for a process id, via the Win32 API."""
    try:
        k32 = ctypes.windll.kernel32
        h = k32.OpenProcess(0x1000, False, pid)  # PROCESS_QUERY_LIMITED_INFORMATION
        if not h:
            return ""
        try:
            buf = ctypes.create_unicode_buffer(1024)
            size = ctypes.c_ulong(len(buf))
            if k32.QueryFullProcessImageNameW(h, 0, buf, ctypes.byref(size)):
                return Path(buf.value).stem
        finally:
            k32.CloseHandle(h)
    except Exception:
        pass
    return ""


def load_config() -> dict:
    try:
        return {**DEFAULTS, **json.loads(CONFIG_FILE.read_text())}
    except Exception:
        return dict(DEFAULTS)


def save_config(cfg: dict):
    CONFIG_DIR.mkdir(parents=True, exist_ok=True)
    CONFIG_FILE.write_text(json.dumps(cfg, indent=2))


# ---------------------------------------------------------------- server client

class SignedOut(Exception):
    pass


def _check(r):
    """Raise with the server's own message (it explains what to do) instead of a bare HTTP code."""
    if r.status_code == 401 and "/api/auth/" not in r.url:
        raise SignedOut("You were signed out. Open Settings from the tray icon and sign in again.")
    if not r.ok:
        try:
            detail = r.json().get("detail")
        except ValueError:
            detail = None
        raise RuntimeError(detail if isinstance(detail, str) else f"{r.status_code} {r.text[:200]}")


class Server:
    def __init__(self, cfg):
        self.cfg = cfg

    @property
    def base(self):
        return self.cfg["server_url"].rstrip("/")

    def _h(self):
        return {"Authorization": f"Bearer {self.cfg['token']}"}

    def ping(self):
        r = requests.get(f"{self.base}/api/ping", headers=self._h(), timeout=8)
        _check(r)
        return r.json()

    def login(self, username, password):
        """Swap a username and password for this PC's own key. The password itself is never saved."""
        device = f"Windows app: {os.environ.get('COMPUTERNAME', 'this PC')}"
        r = requests.post(f"{self.base}/api/auth/login", json={"username": username, "password": password,
                                                                "device": device}, timeout=15)
        _check(r)
        return r.json()

    def logout(self):
        try:
            requests.post(f"{self.base}/api/auth/logout", headers=self._h(), timeout=8)
        except requests.RequestException:
            pass

    def create_guide(self, title, library="private"):
        r = requests.post(f"{self.base}/api/guides", json={"title": title, "library": library}, headers=self._h(), timeout=15)
        _check(r)
        return r.json()

    def add_step(self, guide_id, event, jpeg):
        files = {"screenshot": ("shot.jpg", jpeg, "image/jpeg")} if jpeg else None
        r = requests.post(f"{self.base}/api/guides/{guide_id}/steps", data={"event": json.dumps(event)},
                          files=files, headers=self._h(), timeout=30)
        r.raise_for_status()


# ---------------------------------------------------------------- recorder

class Recorder:
    def __init__(self, cfg, notify):
        self.cfg = cfg
        self.server = Server(cfg)
        self.notify = notify
        self.guide = None
        self.paused = False
        self.events = queue.Queue()     # raw input from the hooks
        self.pictures = queue.Queue()   # steps whose picture still has to be checked for private info
        self.uploads = queue.Queue()    # finished steps waiting to be sent
        self.typing = None              # {"target": ..., "chars": [], "x", "y"} while typing into a field
        self.mode, self.hwnd, self.pid, self.region, self.ignored = "screen", None, None, None, 0
        self.mods = set()
        self.failed = 0
        self.unchecked = 0              # pictures left out because they couldn't be checked for private info
        self.typed = []                 # private, or typed with "Include what I type" off: hidden in later pictures too
        self.blur = False               # set at the start of each recording
        threading.Thread(target=self._capture_loop, daemon=True).start()
        threading.Thread(target=self._picture_loop, daemon=True).start()
        threading.Thread(target=self._upload_loop, daemon=True).start()
        mouse.Listener(on_click=self._on_click).start()
        keyboard.Listener(on_press=self._on_press, on_release=self._on_release).start()

    @property
    def active(self):
        return self.guide is not None and not self.paused

    # ----- hooks: keep these tiny, Windows drops slow low-level hooks
    def _on_click(self, x, y, button, pressed):
        if pressed and self.active and button in (mouse.Button.left, mouse.Button.right):
            self.events.put(("click", x, y, button == mouse.Button.right))

    def _on_press(self, key):
        if key in (keyboard.Key.ctrl_l, keyboard.Key.ctrl_r, keyboard.Key.alt_l, keyboard.Key.alt_r,
                   keyboard.Key.alt_gr, keyboard.Key.cmd, keyboard.Key.cmd_r):
            self.mods.add(str(key).split(".")[1].split("_")[0])
            if key in (keyboard.Key.alt_r, keyboard.Key.alt_gr):
                self.mods.add("altgr")
            return
        if self.active:
            self.events.put(("key", key, frozenset(self.mods)))

    def _on_release(self, key):
        name = getattr(key, "name", "") or ""
        if name.startswith(("ctrl", "alt", "cmd")):
            self.mods.discard(name.split("_")[0])
            if name in ("alt_r", "alt_gr"):
                self.mods.discard("altgr")

    # ----- control
    def start(self, title, mode="screen", hwnd=None, region=None, library="private"):
        """mode: "screen" (monitor under the pointer), "window" (only the app window `hwnd`),
        or "region" (only the screen rectangle `region`)."""
        self.mode, self.hwnd, self.region = mode, hwnd, region
        self.pid = win.window_pid(hwnd) if hwnd else None
        self.ignored = 0
        self.typed, self.unchecked = [], 0
        self.blur = self.cfg.get("blur_before_capture", True) and screen_text.available()
        self.guide = self.server.create_guide(title, library)
        self.paused = False
        self.typing = None
        self.failed = 0

    def stop(self):
        self.events.put(("flush",))
        self.events.join()          # finish capturing everything already clicked or typed
        guide, self.guide = self.guide, None
        self.pictures.join()
        self.uploads.join()
        return guide

    # ----- capture worker
    def _capture_loop(self):
        with uia.UIAutomationInitializerInThread():
            while True:
                ev = self.events.get()
                try:
                    if ev[0] == "click":
                        self._flush_typing()
                        self._handle_click(*ev[1:])
                    elif ev[0] == "key":
                        self._handle_key(*ev[1:])
                    elif ev[0] == "flush":
                        self._flush_typing()
                except Exception as e:
                    print("capture error:", e, file=sys.stderr)
                finally:
                    self.events.task_done()

    def _rect_for(self, x, y):
        """The area to photograph for an action at (x, y), or None when it is outside the chosen app/region."""
        with mss.mss() as sct:
            monitors = sct.monitors[1:]
        window = popup = None
        if self.mode == "window":
            window = win.window_rect(self.hwnd)
            if window is None:
                return None  # the app was closed or minimised
            root = win.root_window_at(x, y)
            if root and root != self.hwnd and win.window_pid(root) == self.pid:
                popup = win.window_rect(root)  # the app's own menu, dropdown or dialog
        return geo.capture_rect(self.mode, x, y, monitors, window=window, popup=popup, region=self.region)

    def _grab(self, rect):
        with mss.mss() as sct:
            shot = sct.grab(rect)
        return Image.frombytes("RGB", shot.size, shot.bgra, "raw", "BGRX")

    def _describe_control(self, c, area):
        if c is None:
            return {}, "", ""
        label, node = "", c
        for _ in range(4):  # unnamed icons often sit inside a named parent
            try:
                label = (node.Name or "").strip()
            except Exception:
                label = ""
            if label:
                break
            node = node.GetParentControl()
            if node is None:
                break
        ctype = c.ControlTypeName
        role = ROLE_BY_TYPE.get(ctype, "")
        checked = None
        if role == "checkbox":
            try:
                checked = c.GetTogglePattern().ToggleState == 1
            except Exception:
                pass
        r = c.BoundingRectangle
        rect = geo.local_box(area, geo.from_ltrb(r.left, r.top, r.right, r.bottom))
        try:
            top = c.GetTopLevelControl()
            window = top.Name if top else ""
        except Exception:
            window = ""
        proc = process_name(c.ProcessId)
        target = {"label": label[:80], "tag": ctype.replace("Control", ""), "role": role, "rect": rect,
                  "checked": checked, "selector": f"{proc}|{window}|{c.AutomationId or label}|{ctype}"}
        try:
            if getattr(c, "IsPassword", False):
                target["field_type"] = "password"
        except Exception:
            pass
        return target, window, proc

    def _base_event(self, kind, target, window, proc, area):
        return {"kind": kind, "target": target, "vw": area["width"], "vh": area["height"],
                "page_title": window or proc, "url": f"app://{proc}" if proc else ""}

    def _handle_click(self, x, y, right):
        area = self._rect_for(x, y)
        if area is None:
            self.ignored += 1
            return
        img = self._grab(area)   # photograph first, before the click changes the screen
        c = uia.ControlFromPoint(x, y)
        if c is not None and c.ProcessId == os.getpid():
            return  # our own tray menu or dialogs
        target, window, proc = self._describe_control(c, area)
        ev = self._base_event("click", target, window, proc, area)
        lx, ly = geo.to_local(area, x, y)
        ev.update(click_x=lx, click_y=ly)
        if right:
            ev["text"] = f"Right-click **{target['label']}**" if target.get("label") else "Right-click the highlighted area"
        self._queue(ev, img)

    def _in_scope_for_keys(self):
        """Keys count only when the chosen app is in front (window mode)."""
        if self.mode != "window":
            return True
        fg = win.foreground_window()
        return bool(fg) and win.window_pid(fg) == self.pid

    def _handle_key(self, key, mods):
        if not self._in_scope_for_keys():
            return
        char = getattr(key, "char", None)
        if typing_rules.is_shortcut(mods, char):
            mods = mods & typing_rules.CONTROL_KEYS
            if char and ord(char[0]) < 32:   # Ctrl+S arrives as '\x13'
                char = chr(ord(char[0]) + 64)
            name = (char or getattr(key, "name", "") or "").upper()
            if mods >= {"ctrl", "alt"} and name in ("R", "P"):
                return  # our own hotkeys
            if name:
                self._flush_typing()
                combo = "+".join([m.capitalize() if m != "cmd" else "Win" for m in sorted(mods)] + [name])
                self._queue({"kind": "key", "value": combo, "target": {}}, None)
            return
        if key == keyboard.Key.enter:
            self._flush_typing(pressed_enter=True)
            return
        if key == keyboard.Key.tab:
            self._flush_typing()
            return
        if key == keyboard.Key.backspace and self.typing:
            if self.typing["chars"]:
                self.typing["chars"].pop()
            return
        if key == keyboard.Key.space:
            char = " "
        if not char:
            return
        if self.typing is None:
            c = uia.GetFocusedControl()
            if c is not None and c.ProcessId == os.getpid():
                return
            x, y = (c.BoundingRectangle.xcenter(), c.BoundingRectangle.ycenter()) if c else (0, 0)
            area = self._rect_for(x, y)
            if area is None:
                return  # typing outside the chosen app/region
            target, window, proc = self._describe_control(c, area)
            self.typing = {"target": target, "window": window, "proc": proc, "chars": [], "x": x, "y": y,
                           "terminal": c if self._is_terminal(c, proc) else None}
        self.typing["chars"].append(char)

    def _is_terminal(self, c, proc):
        try:
            top = c.GetTopLevelControl() if c else None
            return typing_rules.is_terminal(top.ClassName if top else "", c.ClassName if c else "", proc)
        except Exception:
            return typing_rules.is_terminal("", "", proc)

    def _shown_in_terminal(self, c, value):
        """A terminal doesn't say when it asks for a password, so typed text only counts once it is on its screen."""
        try:
            pattern = c.GetPattern(uia.PatternId.TextPattern)
            screen = "\n".join(r.GetText(-1) for r in pattern.GetVisibleRanges()) if pattern else ""
        except Exception:
            screen = ""  # PuTTY and others can't be read: leave the text out
        return typing_rules.shown_after_prompt(value, screen)

    def _flush_typing(self, pressed_enter=False):
        t, self.typing = self.typing, None
        if not t:
            if pressed_enter:
                self._queue({"kind": "key", "value": "Enter", "target": {}}, None)
            return
        value = "".join(t["chars"])
        if not value.strip() and not pressed_enter:
            return
        area = self._rect_for(t["x"], t["y"])
        if area is None:
            return
        img = self._grab(area)
        ev = self._base_event("type", t["target"], t["window"], t["proc"], area)
        ev["pressed_enter"] = pressed_enter
        hide = []
        if t.get("terminal") is not None and not self._shown_in_terminal(t["terminal"], value):
            pass  # maybe a password
        elif t["target"].get("field_type") != "password":
            private = self.cfg.get("blur_before_capture", True) and private_text.is_private(value, self._words())
            if private or not self.cfg.get("record_typed_values", True):
                # Out of the text, and hidden in this picture by the field's place, however well it can be read.
                if len(value.strip()) >= 3:  # shorter ones would blur half the screen
                    self.typed.append(value.strip())
                hide = [t["target"].get("rect")]
            else:
                ev["value"] = value
        self._queue(ev, img, hide)

    def _queue(self, ev, img, hide=()):
        if self.guide:
            self.pictures.put((self.guide["id"], ev, img, [r for r in hide if r], tuple(self.typed)))

    # ----- picture worker: blur private info in memory, so it never leaves this PC. On its own thread because
    # reading a screen takes a moment, and the next click must be photographed straight away.
    def _words(self):
        return private_text.split_words(self.cfg.get("blur_words", ""))

    def _finish_picture(self, img, hide, typed):
        boxes = [(r["x"], r["y"], r["w"], r["h"]) for r in hide]
        if self.blur:
            boxes += private_text.find(screen_text.read(img), [*self._words(), *typed])
        img = private_text.blur(img, boxes)
        buf = io.BytesIO()
        img.save(buf, "JPEG", quality=85)
        return buf.getvalue()

    def _picture_loop(self):
        while True:
            gid, ev, img, hide, typed = self.pictures.get()
            jpeg = None
            try:
                jpeg = self._finish_picture(img, hide, typed) if img else None
            except Exception as e:  # never send a picture that couldn't be checked; the step still goes
                print("blur failed, picture left out:", e, file=sys.stderr)
                self.unchecked += 1
            finally:
                self.uploads.put((gid, ev, jpeg))
                self.pictures.task_done()

    # ----- upload worker (keeps order, retries while the server is unreachable)
    def _upload_loop(self):
        while True:
            gid, ev, jpeg = self.uploads.get()
            for attempt in range(5):
                try:
                    self.server.add_step(gid, ev, jpeg)
                    break
                except Exception as e:
                    print("upload failed:", e, file=sys.stderr)
                    time.sleep(2 * (attempt + 1))
            else:
                self.failed += 1
            self.uploads.task_done()


# ---------------------------------------------------------------- dialogs (tkinter)

def start_dialog(cfg: dict) -> dict | None:
    """Ask what to record and how much of the screen to capture. Returns
    {title, mode, hwnd, library} or None if cancelled."""
    import tkinter as tk
    from tkinter import ttk

    windows = win.app_windows(process_name)
    root = tk.Tk(); root.title(f"{APP}: new recording"); root.attributes("-topmost", True); root.resizable(False, False)
    frm = ttk.Frame(root, padding=16); frm.pack(fill="both")
    title = tk.StringVar(); mode = tk.StringVar(value=cfg.get("capture_mode", "screen"))
    library = tk.StringVar(value=cfg.get("library", "private"))
    ttk.Label(frm, text="What task are you recording?").grid(row=0, column=0, columnspan=2, sticky="w")
    entry = ttk.Entry(frm, textvariable=title, width=52); entry.grid(row=1, column=0, columnspan=2, pady=(2, 12), sticky="we")
    ttk.Label(frm, text="Capture").grid(row=2, column=0, columnspan=2, sticky="w")
    for i, m in enumerate(geo.MODES):
        ttk.Radiobutton(frm, text=geo.MODE_LABELS[m], value=m, variable=mode).grid(row=3 + i, column=0, columnspan=2, sticky="w")
    lb = tk.Listbox(frm, height=8, width=60, exportselection=False)
    for w_ in windows:
        lb.insert("end", f"{w_['title'][:60]}   ({w_['app']})")
    if windows:
        lb.selection_set(0)
    lb.grid(row=6, column=0, columnspan=2, pady=(4, 4), sticky="we")
    hint = ttk.Label(frm, foreground="#667085"); hint.grid(row=7, column=0, columnspan=2, sticky="w")
    ttk.Label(frm, text="Save to").grid(row=8, column=0, sticky="w", pady=(10, 0))
    ttk.Combobox(frm, textvariable=library, state="readonly", values=["private", "shared"], width=12).grid(
        row=8, column=1, sticky="w", pady=(10, 0))
    result = {}

    def sync(*_):
        m = mode.get()
        lb.configure(state="normal" if m == "window" else "disabled")
        hint.configure(text={"screen": "Each step shows the whole monitor you clicked on.",
                             "window": "Only clicks in this app are recorded; steps show just its window.",
                             "region": "After Start, drag over the area to record. Clicks outside it are ignored."}[m])

    def go(*_):
        m = mode.get()
        if m == "window" and not lb.curselection():
            hint.configure(text="Pick the app to record."); return
        result.update(title=title.get().strip(), mode=m, library=library.get(),
                      hwnd=windows[lb.curselection()[0]]["hwnd"] if m == "window" else None)
        root.destroy()

    mode.trace_add("write", sync); sync()
    btns = ttk.Frame(frm); btns.grid(row=9, column=0, columnspan=2, sticky="e", pady=(14, 0))
    ttk.Button(btns, text="Cancel", command=root.destroy).pack(side="left", padx=4)
    ttk.Button(btns, text="Start recording", command=go).pack(side="left")
    root.bind("<Return>", go); root.bind("<Escape>", lambda _: root.destroy())
    entry.focus_set()
    root.mainloop()
    return result or None


def select_region() -> dict | None:
    """Dim every monitor and let the person drag a rectangle. Returns it in screen pixels, or None (Esc)."""
    import tkinter as tk
    with mss.mss() as sct:
        desk = sct.monitors[0]
    root = tk.Tk(); root.overrideredirect(True); root.attributes("-topmost", True); root.attributes("-alpha", 0.35)
    root.geometry(f"{desk['width']}x{desk['height']}+{desk['left']}+{desk['top']}")
    cv = tk.Canvas(root, bg="black", highlightthickness=0, cursor="crosshair"); cv.pack(fill="both", expand=True)
    cv.create_text(desk["width"] // 2, 40, fill="white", font=("Segoe UI", 16),
                   text="Drag over the area to record.  Esc to cancel.")
    state = {"start": None, "box": None, "rect": None}

    def down(e):
        state["start"] = (e.x_root, e.y_root)
        state["box"] = cv.create_rectangle(e.x, e.y, e.x, e.y, outline="#f25c2a", width=3)

    def move(e):
        if state["start"]:
            x0, y0 = state["start"]
            cv.coords(state["box"], x0 - desk["left"], y0 - desk["top"], e.x, e.y)

    def up(e):
        if not state["start"]:
            return
        x0, y0 = state["start"]
        state["rect"] = geo.normalize_drag(x0, y0, e.x_root, e.y_root)
        if state["rect"]:
            root.destroy()
        else:  # too small: try again
            cv.delete(state["box"]); state["start"] = None

    cv.bind("<ButtonPress-1>", down); cv.bind("<B1-Motion>", move); cv.bind("<ButtonRelease-1>", up)
    root.bind("<Escape>", lambda _: root.destroy())
    root.focus_force()
    root.mainloop()
    return state["rect"]


def settings_dialog(cfg: dict, on_save):
    """Server address and sign-in. Signing in stores a per-PC key, never the password."""
    import tkinter as tk
    from tkinter import messagebox
    root = tk.Tk(); root.title(f"{APP} settings"); root.attributes("-topmost", True); root.resizable(False, False)
    frm = tk.Frame(root, padx=16, pady=14); frm.pack()
    state = {"token": cfg.get("token", ""), "user": cfg.get("user")}
    url = tk.StringVar(value=cfg["server_url"])
    typed = tk.BooleanVar(value=cfg["record_typed_values"])
    blur = tk.BooleanVar(value=cfg.get("blur_before_capture", True)); words = tk.StringVar(value=cfg.get("blur_words", ""))
    uname = tk.StringVar(value=(state["user"] or {}).get("username", "")); pw = tk.StringVar()
    tk.Label(frm, text="Server URL").grid(row=0, column=0, sticky="w")
    tk.Entry(frm, textvariable=url, width=44).grid(row=1, column=0, columnspan=2, pady=(0, 10))
    acct = tk.LabelFrame(frm, text="Account", padx=10, pady=8); acct.grid(row=2, column=0, columnspan=2, sticky="we")
    tk.Checkbutton(frm, text="Include what I type in step text (passwords are never recorded)",
                   variable=typed).grid(row=4, column=0, columnspan=2, sticky="w", pady=(10, 0))
    tk.Checkbutton(frm, text="Blur private info before each screenshot is sent", variable=blur).grid(
        row=5, column=0, columnspan=2, sticky="w")
    tk.Label(frm, fg="#667085", justify="left", text="Emails, phone, card and ID numbers and IP addresses, plus these words\n"
             "(separate them with commas):" if screen_text.available() else screen_text.HELP).grid(
        row=6, column=0, columnspan=2, sticky="w", padx=(22, 0))
    tk.Entry(frm, textvariable=words, width=40).grid(row=7, column=0, columnspan=2, sticky="w", padx=(24, 0))

    def values():
        return {"server_url": url.get().strip(), "token": state["token"], "user": state["user"],
                "record_typed_values": typed.get(), "blur_before_capture": blur.get(), "blur_words": words.get()}

    def sign_in(_e=None):
        try:
            r = Server(values()).login(uname.get().strip(), pw.get())
        except Exception as e:
            messagebox.showerror(APP, f"Could not sign in:\n{e}", parent=root)
            return
        state.update(token=r["token"], user=r["user"]); pw.set("")
        on_save(values()); draw()

    def sign_out():
        Server(values()).logout()
        state.update(token="", user=None); on_save(values()); draw()

    def test():
        try:
            info = Server(values()).ping()
            ai = info.get("ai", {})
            who = (info.get("user") or {}).get("display_name", "")
            messagebox.showinfo(APP, f"Connected as {who}.\nAI: {ai.get('provider')} {ai.get('model') or ''}", parent=root)
        except Exception as e:
            messagebox.showerror(APP, f"Could not connect:\n{e}", parent=root)

    def draw():
        for w in acct.winfo_children():
            w.destroy()
        if state["user"]:
            u = state["user"]
            tk.Label(acct, text=f"Signed in as {u['display_name']} ({u['username']})").grid(row=0, column=0, sticky="w")
            row = tk.Frame(acct); row.grid(row=1, column=0, sticky="w", pady=(8, 0))
            tk.Button(row, text="Test connection", command=test).pack(side="left", padx=(0, 6))
            tk.Button(row, text="Sign out", command=sign_out).pack(side="left")
        else:
            tk.Label(acct, text="Username").grid(row=0, column=0, sticky="w")
            e = tk.Entry(acct, textvariable=uname, width=30); e.grid(row=0, column=1, pady=2)
            tk.Label(acct, text="Password").grid(row=1, column=0, sticky="w")
            p = tk.Entry(acct, textvariable=pw, width=30, show="•"); p.grid(row=1, column=1, pady=2)
            p.bind("<Return>", sign_in)
            tk.Button(acct, text="Sign in", command=sign_in, default="active").grid(row=2, column=1, sticky="e", pady=(6, 0))
            tk.Label(acct, text="Your admin sends you an invite link to set your password.", fg="#667085").grid(
                row=3, column=0, columnspan=2, sticky="w", pady=(6, 0))
            (p if uname.get() else e).focus_set()

    def close():
        on_save(values()); root.destroy()

    draw()
    btns = tk.Frame(frm); btns.grid(row=8, column=0, columnspan=2, sticky="e", pady=(12, 0))
    tk.Button(btns, text="Done", command=close).pack(side="left")
    root.protocol("WM_DELETE_WINDOW", close)
    root.mainloop()


# ---------------------------------------------------------------- tray app

def make_icon(color=(29, 35, 51), dot=(242, 92, 42)) -> Image.Image:
    img = Image.new("RGBA", (64, 64), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    d.rounded_rectangle([0, 0, 63, 63], radius=14, fill=color)
    for i, (x, y) in enumerate([(14, 46), (24, 36), (32, 36), (40, 28), (46, 22)]):
        d.ellipse([x - 3, y - 3, x + 3, y + 3], fill=(255, 255, 255))
    d.ellipse([43, 11, 57, 25], fill=dot)
    return img


class TrayApp:
    def __init__(self):
        self.cfg = load_config()
        self.idle_icon = make_icon()
        self.rec_icon = make_icon(color=(180, 35, 24), dot=(255, 255, 255))
        self.icon = pystray.Icon(APP, self.idle_icon, APP, menu=self._menu())
        self.rec = Recorder(self.cfg, self.notify)
        self.busy = threading.Lock()

    def notify(self, msg):
        try:
            self.icon.notify(msg, APP)
        except Exception:
            pass

    def _menu(self):
        M = pystray.MenuItem
        return pystray.Menu(
            M(lambda _: "Stop recording" if self.rec and self.rec.guide else "Start recording  (Ctrl+Alt+R)",
              lambda: self.toggle(), default=True),
            M(lambda _: "Resume" if self.rec and self.rec.paused else "Pause  (Ctrl+Alt+P)", lambda: self.pause(),
              enabled=lambda _: bool(self.rec and self.rec.guide)),
            pystray.Menu.SEPARATOR,
            M("Open guide library", lambda: webbrowser.open(f"{self.cfg['server_url'].rstrip('/')}/app/")),
            M("Settings…", lambda: threading.Thread(target=self.settings, daemon=True).start()),
            M("Quit", lambda: self.quit()),
        )

    def refresh(self):
        recording = bool(self.rec.guide)
        self.icon.icon = self.rec_icon if recording and not self.rec.paused else self.idle_icon
        self.icon.title = f"{APP}: {'paused' if self.rec.paused else 'recording'}" if recording else APP
        self.icon.update_menu()

    def toggle(self):
        threading.Thread(target=self._toggle, daemon=True).start()

    def _toggle(self):
        if not self.busy.acquire(blocking=False):
            return
        try:
            if self.rec.guide:
                guide = self.rec.stop()
                self.refresh()
                msg = "Recording saved. Opening the editor…"
                if self.rec.failed:
                    msg += f" ({self.rec.failed} steps failed to upload)"
                if self.rec.unchecked:
                    msg += f" {self.rec.unchecked} steps have no picture because it couldn't be checked for private info."
                if self.rec.ignored:
                    msg += f" Ignored {self.rec.ignored} clicks outside the chosen area."
                self.notify(msg)
                webbrowser.open(f"{self.cfg['server_url'].rstrip('/')}/app/#/guide/{guide['id']}")
            else:
                if not self.cfg.get("token"):
                    self.notify("Sign in first: the Settings window is opening.")
                    return self.settings()
                choice = start_dialog(self.cfg)
                if not choice:
                    return
                self.cfg.update(capture_mode=choice["mode"], library=choice["library"])
                save_config(self.cfg)
                region = None
                if choice["mode"] == "region":
                    region = select_region()
                    if not region:
                        return
                elif choice["mode"] == "window":
                    win.bring_to_front(choice["hwnd"])
                try:
                    self.rec.start(choice["title"], choice["mode"], choice["hwnd"], region, choice["library"])
                except SignedOut as e:
                    self.cfg.update(token="", user=None); save_config(self.cfg)
                    self.notify(str(e))
                    return
                except Exception as e:
                    self.notify(f"Couldn't start recording: {e}")
                    return
                self.refresh()
                where = {"screen": "", "window": " (only this app)", "region": " (only the selected area)"}[choice["mode"]]
                msg = f"Recording{where}. Click through your task, then press Ctrl+Alt+R to stop."
                if self.cfg.get("blur_before_capture", True) and not self.rec.blur:
                    msg += " Private info will NOT be blurred: see Settings."
                self.notify(msg)
        finally:
            self.busy.release()

    def pause(self):
        if self.rec.guide:
            self.rec.events.put(("flush",))
            self.rec.paused = not self.rec.paused
            self.refresh()

    def settings(self):
        def on_save(values):
            self.cfg.update(values)
            save_config(self.cfg)
        settings_dialog(self.cfg, on_save)

    def quit(self):
        if self.rec.guide:
            self.rec.stop()
        self.icon.stop()

    def run(self):
        hk = keyboard.GlobalHotKeys({"<ctrl>+<alt>+r": self.toggle, "<ctrl>+<alt>+p": self.pause})
        hk.start()
        if not self.cfg.get("token"):
            threading.Thread(target=self.settings, daemon=True).start()
        self.icon.run()


def already_running() -> bool:
    """True if another Trailmark is in the tray (Start at sign-in plus a Start menu click would make two)."""
    try:
        k32 = ctypes.WinDLL("kernel32", use_last_error=True)
        # Kept for the life of the process; Windows frees it when Trailmark exits.
        globals()["_instance_mutex"] = k32.CreateMutexW(None, False, "Local\\TrailmarkRecorder")
        return ctypes.get_last_error() == 183  # ERROR_ALREADY_EXISTS
    except Exception:
        return False


def check_text_recognition() -> int:
    """`Trailmark.exe --check-text-recognition`, used by the build: 0 works, 3 Windows has none, 4 it's broken."""
    if screen_text.OcrEngine is None:
        return 4
    if not screen_text.available():
        return 3
    try:
        screen_text.read(Image.new("RGB", (400, 200), "white"))
        return 0
    except Exception:
        return 4


if __name__ == "__main__":
    if "--check-text-recognition" in sys.argv:
        sys.exit(check_text_recognition())
    if already_running():
        ctypes.windll.user32.MessageBoxW(None, "Trailmark is already running. Look for its icon in the taskbar "
                                         "corner (click ^ if it's hidden).", APP, 0x40)
        sys.exit(0)
    TrayApp().run()
