# Windows app

`Trailmark.exe` records clicks and typing in **any** Windows program (desktop apps, the browser, Explorer, Office...)
and uploads each step to your server.

> No screenshots of the Windows app yet: it was built on GitHub's Windows runners but hasn't been run on a real PC.
> Add them here after the first real test (see [dev log](devlog.md)).

## Install

1. Download `Trailmark.exe`: in the repo, **Actions → Build Windows recorder → latest run → Artifacts**, or from
   **Releases** once a version tag (`v0.1.0`) is pushed.
2. Run it. SmartScreen warns because the file isn't code-signed: **More info → Run anyway**.
3. The settings window opens the first time: enter the **Server URL** (`http://<server-ip>:8080`) and the **access
   token**, click **Test connection**, then **Save**.

A tray icon (dark square, orange dot) appears. Right-click it for the menu.

## Record

1. Press **Ctrl+Alt+R** (or click the tray icon) and name the task, e.g. "Submit an expense report".
2. The icon turns red. Do the task normally.
3. Press **Ctrl+Alt+R** again. The guide opens in the editor in your browser.

| | |
|---|---|
| Ctrl+Alt+R | Start / stop |
| Ctrl+Alt+P | Pause / resume (nothing is recorded while paused) |
| Tray → Open guide library | Opens the editor |
| Tray → Settings… | Server, token, typed-text setting |

## What gets recorded

- **Clicks** (left and right): a screenshot of the monitor you clicked on, and the name of the control under the
  pointer, read through Windows UI Automation (the same information screen readers use). Unnamed icons use their
  parent's name.
- **Typing**: buffered per field and sent as one step ("Type `hello` into **Search**") when you press Enter/Tab or
  click elsewhere. **Password fields are never recorded.** Untick "Include what I type" in Settings to record
  "Fill in **Search**" instead.
- **Shortcuts** like Ctrl+S become "Press **Ctrl+S**".
- Clicks on Trailmark's own menu and dialogs are ignored.

Steps upload in the background in order. If the server is unreachable, each step retries for ~30 seconds; the stop
notification says how many failed.

Settings are stored in `%APPDATA%\Trailmark\config.json`.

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
