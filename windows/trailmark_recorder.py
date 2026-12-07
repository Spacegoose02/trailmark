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

APP = "Trailmark"
CONFIG_DIR = Path(os.environ.get("APPDATA", Path.home())) / APP
CONFIG_FILE = CONFIG_DIR / "config.json"
DEFAULTS = {"server_url": "http://localhost:8080", "token": "", "record_typed_values": True}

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
        r.raise_for_status()
        return r.json()

    def create_guide(self, title):
        r = requests.post(f"{self.base}/api/guides", json={"title": title}, headers=self._h(), timeout=15)
        r.raise_for_status()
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
        self.uploads = queue.Queue()    # finished steps waiting to be sent
        self.typing = None              # {"control": info, "chars": [], "shot": ...}
        self.mods = set()
        self.failed = 0
        threading.Thread(target=self._capture_loop, daemon=True).start()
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
            return
        if self.active:
            self.events.put(("key", key, frozenset(self.mods)))

    def _on_release(self, key):
        name = getattr(key, "name", "") or ""
        if name.startswith(("ctrl", "alt", "cmd")):
            self.mods.discard(name.split("_")[0])

    # ----- control
    def start(self, title):
        self.guide = self.server.create_guide(title)
        self.paused = False
        self.typing = None
        self.failed = 0

    def stop(self):
        self.events.put(("flush",))
        self.events.join()          # finish capturing everything already clicked or typed
        guide, self.guide = self.guide, None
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

    def _screenshot(self, x, y):
        with mss.mss() as sct:
            mon = next((m for m in sct.monitors[1:] if m["left"] <= x < m["left"] + m["width"]
                        and m["top"] <= y < m["top"] + m["height"]), sct.monitors[1])
            shot = sct.grab(mon)
        img = Image.frombytes("RGB", shot.size, shot.bgra, "raw", "BGRX")
        buf = io.BytesIO()
        img.save(buf, "JPEG", quality=85)
        return buf.getvalue(), mon

    def _describe_control(self, c, mon):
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
        rect = {"x": r.left - mon["left"], "y": r.top - mon["top"], "w": r.width(), "h": r.height()}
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

    def _base_event(self, kind, target, window, proc, mon):
        return {"kind": kind, "target": target, "vw": mon["width"], "vh": mon["height"],
                "page_title": window or proc, "url": f"app://{proc}" if proc else ""}

    def _handle_click(self, x, y, right):
        jpeg, mon = self._screenshot(x, y)
        c = uia.ControlFromPoint(x, y)
        if c is not None and c.ProcessId == os.getpid():
            return  # our own tray menu or dialogs
        target, window, proc = self._describe_control(c, mon)
        ev = self._base_event("click", target, window, proc, mon)
        ev.update(click_x=x - mon["left"], click_y=y - mon["top"])
        if right:
            ev["text"] = f"Right-click **{target['label']}**" if target.get("label") else "Right-click the highlighted area"
        self._queue(ev, jpeg)

    def _handle_key(self, key, mods):
        char = getattr(key, "char", None)
        if mods & {"ctrl", "alt", "cmd"}:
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
            with mss.mss() as sct:
                mon = next((m for m in sct.monitors[1:] if m["left"] <= x < m["left"] + m["width"]
                            and m["top"] <= y < m["top"] + m["height"]), sct.monitors[1])
            target, window, proc = self._describe_control(c, mon)
            self.typing = {"target": target, "window": window, "proc": proc, "mon": mon, "chars": [], "x": x, "y": y}
        self.typing["chars"].append(char)

    def _flush_typing(self, pressed_enter=False):
        t, self.typing = self.typing, None
        if not t:
            if pressed_enter:
                self._queue({"kind": "key", "value": "Enter", "target": {}}, None)
            return
        value = "".join(t["chars"])
        if not value.strip() and not pressed_enter:
            return
        jpeg, _ = self._screenshot(t["x"], t["y"])
        ev = self._base_event("type", t["target"], t["window"], t["proc"], t["mon"])
        ev["pressed_enter"] = pressed_enter
        if self.cfg.get("record_typed_values", True) and t["target"].get("field_type") != "password":
            ev["value"] = value
        self._queue(ev, jpeg)

    def _queue(self, ev, jpeg):
        if self.guide:
            self.uploads.put((self.guide["id"], ev, jpeg))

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

def ask_title() -> str | None:
    import tkinter as tk
    from tkinter import simpledialog
    root = tk.Tk(); root.withdraw(); root.attributes("-topmost", True)
    title = simpledialog.askstring(APP, "What task are you recording?\n(e.g. Submit an expense report)", parent=root)
    root.destroy()
    return title


def settings_dialog(cfg: dict, on_save):
    import tkinter as tk
    from tkinter import messagebox
    root = tk.Tk(); root.title(f"{APP} settings"); root.attributes("-topmost", True); root.resizable(False, False)
    frm = tk.Frame(root, padx=16, pady=14); frm.pack()
    url = tk.StringVar(value=cfg["server_url"]); tok = tk.StringVar(value=cfg["token"])
    typed = tk.BooleanVar(value=cfg["record_typed_values"])
    tk.Label(frm, text="Server URL").grid(row=0, column=0, sticky="w")
    tk.Entry(frm, textvariable=url, width=44).grid(row=1, column=0, columnspan=2, pady=(0, 8))
    tk.Label(frm, text="Access token").grid(row=2, column=0, sticky="w")
    tk.Entry(frm, textvariable=tok, width=44, show="•").grid(row=3, column=0, columnspan=2, pady=(0, 8))
    tk.Checkbutton(frm, text="Include what I type in step text (passwords are never recorded)",
                   variable=typed).grid(row=4, column=0, columnspan=2, sticky="w")

    def values():
        return {"server_url": url.get().strip(), "token": tok.get().strip(), "record_typed_values": typed.get()}

    def test():
        try:
            info = Server(values()).ping()
            ai = info.get("ai", {})
            messagebox.showinfo(APP, f"Connected.\nAI: {ai.get('provider')} {ai.get('model') or ''}", parent=root)
        except Exception as e:
            messagebox.showerror(APP, f"Could not connect:\n{e}", parent=root)

    def save():
        on_save(values()); root.destroy()

    btns = tk.Frame(frm); btns.grid(row=5, column=0, columnspan=2, sticky="e", pady=(12, 0))
    tk.Button(btns, text="Test connection", command=test).pack(side="left", padx=4)
    tk.Button(btns, text="Save", command=save, default="active").pack(side="left")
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
                self.notify(msg)
                webbrowser.open(f"{self.cfg['server_url'].rstrip('/')}/app/#/guide/{guide['id']}")
            else:
                if not self.cfg["token"] and not self.cfg["server_url"]:
                    return self.settings()
                title = ask_title()
                if title is None:
                    return
                try:
                    self.rec.start(title.strip())
                except Exception as e:
                    self.notify(f"Couldn't reach your Trailmark server: {e}. Check Settings.")
                    return
                self.refresh()
                self.notify("Recording. Click through your task, then press Ctrl+Alt+R to stop.")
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
        if not CONFIG_FILE.exists():
            threading.Thread(target=self.settings, daemon=True).start()
        self.icon.run()


if __name__ == "__main__":
    TrayApp().run()
