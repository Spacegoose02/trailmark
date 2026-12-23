# Windows app

`Trailmark.exe` records clicks and typing in **any** Windows program (desktop apps, the browser, Explorer, Office...)
and uploads each step to your server.

> No screenshots of the Windows app yet: it was built on GitHub's Windows runners but hasn't been run on a real PC.
> Add them here after the first real test (see [dev log](devlog.md)).

## Install

1. In Trailmark, open **Get the recorder** and click **Download installer** (`TrailmarkSetup.exe`, also on the
   repo's **Releases** page).
2. Run it. SmartScreen may warn because the file isn't code-signed: **More info → Run anyway**. It installs just for
   you into `%LOCALAPPDATA%\Programs\Trailmark`, with no admin rights, adds Trailmark to the Start menu, and by
   default starts it when you sign in to Windows. Choose **Install for all users** on the first page to put it in
   `Program Files` instead (needs admin).
3. Trailmark starts in the taskbar corner. The settings window opens the first time: enter the **Server URL** (`http://<server-ip>:8080`), then your
   Trailmark **username and password** and click **Sign in**. Your password isn't saved: this PC gets its own key,
   which shows as "Windows app: <PC name>" on your account page and can be signed out from there.
   No account yet? Ask a Trailmark admin for an invite link.

A tray icon (dark square, orange dot) appears. Right-click it for the menu. Starting Trailmark again while it's
running just says so, so the Start menu and sign-in start never give you two.

**Updating:** run the newer installer; it closes Trailmark, replaces it and keeps your sign-in and settings
(`%APPDATA%\Trailmark`). **Uninstalling:** Windows **Settings → Apps → Trailmark**. Your settings folder is left
in place.

**Portable:** `Trailmark.exe` is the same app as one file, for PCs where you can't run installers. Keep it
somewhere permanent (not Downloads, which cleanup tools empty), and note it unpacks itself to `%TEMP%` each time it
starts.

**Serving the downloads yourself:** put `TrailmarkSetup.exe` and/or `Trailmark.exe` in the server's data folder
under `downloads/` (`/DATA/AppData/trailmark/data/downloads/` with the default compose file) and **Get the
recorder** serves them from there, with no internet needed. Otherwise it links to the latest GitHub release.

### If Windows deletes Trailmark

Trailmark watches the keyboard and mouse everywhere, takes screenshots and sends them to a server. That is exactly
what spyware does, so Microsoft Defender and other antivirus can flag an unsigned build that nobody else has run
yet and quarantine it, often as `Trojan:Win32/Wacatac` or a "keylogger". Installing to a proper folder makes the app
easier to find and update but does **not** stop this on its own.

To check, open **Windows Security → Virus & threat protection → Protection history**, or in PowerShell:

```powershell
Get-MpThreatDetection | Where-Object { $_.Resources -match 'Trailmark' } | Format-List InitialDetectionTime, ThreatID, Resources, ActionSuccess
```

Fixes, best first:

1. **Sign the builds.** A code-signing certificate gives the exe a publisher name and lets it build reputation, which
   is what stops both SmartScreen and most of these detections. Options: Microsoft's
   [Artifact Signing](https://azure.microsoft.com/en-us/products/artifact-signing) (formerly Trusted Signing, a
   monthly Azure subscription with identity checks) or [SignPath Foundation](https://signpath.org/) (free for open
   source projects). Either plugs into the *Build Windows recorder* workflow.
2. **Report the false positive** to Microsoft at <https://www.microsoft.com/wdsi/filesubmission> (choose "Incorrectly
   detected as malware"). It's free, and a cleared file usually stays cleared, but each new build may need it again.
3. **Allow it on your PCs.** In a managed fleet, add a Defender exclusion for `%LOCALAPPDATA%\Programs\Trailmark`
   (or `C:\Program Files\Trailmark`) through Intune or Group Policy. On one PC: **Protection history → the item →
   Actions → Allow** (needs admin).

The installer build already avoids two smaller triggers: it doesn't unpack itself to `%TEMP%` on every start, and the
exe carries a product name and version.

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
- **Terminals** (Command Prompt, PowerShell, Windows Terminal, PuTTY and similar) don't tell Windows when they ask for a
  password. What you type there is only quoted if it can be read on the terminal's screen after a prompt, so commands
  show up and passwords don't. PuTTY's screen can't be read, so its steps never quote what you typed.
- **Shortcuts** like Ctrl+S become "Press **Ctrl+S**".
- Clicks on Trailmark's own menu and dialogs are ignored.

Steps upload in the background in order. If the server is unreachable, each step retries for ~30 seconds; the stop
notification says how many failed.

Settings (server, your device key, last capture mode and library) are stored in `%APPDATA%\Trailmark\config.json`.
If an admin disables your account or you sign the PC out from your account page, the app tells you to sign in again.

## Blur private info before the screenshot is sent

On by default (**Blur private info before each screenshot is sent** in Settings). The app reads each picture with the
text recognition built into Windows and blurs, before anything is uploaded:

- email addresses, phone, card, account and ID numbers, long numbers and IP addresses;
- any words you list in Settings, separated by commas (customer names, a project code name);
- with **Include what I type** off, the field you just typed in, and what you typed wherever it shows up later in the
  recording.

If you type something of that kind, such as a card number, the field is blurred and the step says "Fill in **Card number**" without the value.

This all happens on your PC, and the unblurred picture is never saved or sent. If a picture can't be checked, the step
is sent without it and the stop notification says so.

**Look over the pictures before you share.** Text recognition misses things. One known gap: Windows doesn't read a
line with several 1s in a row, such as the test card `4111 1111 1111 1111`, so a number like that already on the
screen is not blurred. If you type it, the field is blurred anyway. **Find private info** in the editor uses a
different reader and is a good second check.

It needs Windows text recognition for at least one installed language. If there is none, Settings says so, and the
message at the start of each recording says that nothing will be blurred. Add it in Windows **Settings → Time & language → Language &
region**.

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
