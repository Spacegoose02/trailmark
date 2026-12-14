# Windows app

`Trailmark.exe` records clicks and typing in **any** Windows program (desktop apps, the browser, Explorer, Office...)
and uploads each step to your server.

> No screenshots of the Windows app yet: it was built on GitHub's Windows runners but hasn't been run on a real PC.
> Add them here after the first real test (see [dev log](devlog.md)).

## Install

1. Download `Trailmark.exe`: in Trailmark, open **Get the recorder** and click **Download Trailmark.exe**. That
   gets the latest release from GitHub. To serve it from your own server instead (no internet needed), put a copy
   in the data folder as `downloads/Trailmark.exe` (`/DATA/AppData/trailmark/data/downloads/Trailmark.exe` with
   the default compose file). It's also on the repo's **Releases** page.
2. Run it. SmartScreen warns because the file isn't code-signed: **More info → Run anyway**.
3. The settings window opens the first time: enter the **Server URL** (`http://<server-ip>:8080`), then your
   Trailmark **username and password** and click **Sign in**. Your password isn't saved: this PC gets its own key,
   which shows as "Windows app: <PC name>" on your account page and can be signed out from there.
   No account yet? Ask a Trailmark admin for an invite link.

A tray icon (dark square, orange dot) appears. Right-click it for the menu.

## Record

1. Press **Ctrl+Alt+R** (or click the tray icon). A small window asks for:
   - the task name, e.g. "Submit an expense report";
   - **what to capture**:
     - **Whole screen**: the monitor you click on (as before).
     - **One app window**: pick the app from the list. Screenshots show only that window (plus its menus and
       pop-ups), and clicks in other apps are ignored, so chat pop-ups and your second monitor stay out of the guide.
     - **A region I draw**: the screen dims and you drag a rectangle. Only clicks inside it are recorded and
       screenshots are cropped to it.
   - **Save to**: *My guides* (only you) or *Shared* (everyone). You can move it later in the editor.
2. The icon turns red. Do the task normally.
3. Press **Ctrl+Alt+R** again. The guide opens in the editor in your browser. The notification says how many clicks
   were ignored for being outside the chosen window or region.

| | |
|---|---|
| Ctrl+Alt+R | Start / stop |
| Ctrl+Alt+P | Pause / resume (nothing is recorded while paused) |
| Tray → Open guide library | Opens the editor |
| Tray → Settings… | Server, sign in / sign out, typed-text setting |

## What gets recorded

- **Clicks** (left and right): a screenshot of the monitor, window or region you chose, and the name of the control under the
  pointer, read through Windows UI Automation (the same information screen readers use). Unnamed icons use their
  parent's name.
- **Typing**: buffered per field and sent as one step ("Type `hello` into **Search**") when you press Enter/Tab or
  click elsewhere. **Password fields are never recorded.** Untick "Include what I type" in Settings to record
  "Fill in **Search**" instead.
- **Shortcuts** like Ctrl+S become "Press **Ctrl+S**".
- Clicks on Trailmark's own menu and dialogs are ignored.

Steps upload in the background in order. If the server is unreachable, each step retries for ~30 seconds; the stop
notification says how many failed.

Settings (server, your device key, last capture mode and library) are stored in `%APPDATA%\Trailmark\config.json`.
If an admin disables your account or you sign the PC out from your account page, the app tells you to sign in again.

## Build it yourself

```powershell
pip install -r windows\requirements.txt pyinstaller
pyinstaller --onefile --windowed --name Trailmark --icon windows\icon.ico windows\trailmark_recorder.py
```

## Known limits

- Apps running as administrator can't be read by a non-admin recorder (Windows blocks it). Run Trailmark as admin
  to record those.
- Some apps (games, a few Java/Electron apps) don't expose control names; those steps say "Click the highlighted
  area" and the AI polish (with screenshots) fills in a better description.
