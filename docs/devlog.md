# Dev log

What was built, why, and what broke along the way. Newest first.

## 2026-12-23: private values and lost edits

A review of the whole app found these, each reproduced first and now covered by tests.

**Private values.** The extension blurred a card number in the picture and then quoted it in the step. `private.js`
now holds one definition of private for both, and the server refuses to quote card numbers from any recorder.
`guide.json` is public, so `sharing.py` strips secrets from its addresses and drops button names the author has removed.
Secrets inside an address's path can't be told from ordinary ids, so those stay.

**Restoring** keeps blur added since the version was saved, per picture. Replaced pictures are kept in `shots/trash/`
under a `shot_id`, so they come back too. Pictures replaced before this change are gone.

**Saving.** Each field had its own timer and the last call won, so a summary typed just before a title was dropped, and
failures were silent. Edits now add up in one queue that retries, survives signing in again, and is sent before anything
else the editor does. **AI polish** compares before it writes, so it never overwrites an edit or a tip.

**Windows app.** AltGr reaches programs as Ctrl+Alt, so @ and € were recorded as shortcuts. Terminals never report
password prompts, so typed text there has to be visible on the screen. Neither has been tried on a real PC yet.

## 2026-12-23: link controls, trash, handover, reminders, and blur in the Windows app

**Share links** can be turned off (`link_on`) or replaced (a new `share_id`). The editor used to load its pictures and
downloads through the share link, which would have broken them. They now use addresses signed with the server key
(HMAC, valid one to two days), because an `<img>` can't send a bearer token.

**Trash.** `DELETE /api/guides/{id}` sets `deleted_at`. `db.get_guide` hides trashed guides unless asked, so share
pages, comments, jobs and Racky sync all treat them as gone. An hourly task removes them after `TRAILMARK_TRASH_DAYS`.
A Page keeps a trashed guide's place, in case it is restored.

**Handover** changes the owner of everything a disabled person has. It refuses active accounts on purpose: admins
can't read private guides, and handover to yourself would have been a way around that.

**Reminders** and link changes don't touch `updated_at`, so they don't mark translations stale or trigger a Racky sync.

**Windows blur.** The extension can cover text before the picture is taken because it knows the page. In other
programs, asking UI Automation for every control is slow and many apps answer badly, so the app reads the picture
itself with Windows' own OCR (`Windows.Media.Ocr`), in memory on a separate thread, and blurs before uploading.
The build reads sample pictures on a real Windows machine. That showed that Windows drops any line with several 1s in
a row, so a private value you type also blurs its field by position. The build also checks that the OCR parts made it into both exes with `Trailmark.exe --check-text-recognition`.

## 2026-12-23: AI assistants

**MCP server.** `/mcp` lets assistants search, read and draft guides. It uses the official Python SDK, because the
protocol changed a lot in its 2026-07-28 version (no handshake or sessions) and the SDK answers both old and new
clients. It runs inside the server without sessions. Tested with the SDK's client in both modes and with Claude Code.

**API keys.** Until now a script needed someone's login or the server key. Keys belong to a person and have one of three
access levels, checked in one place (`api_keys.check`) before any endpoint runs. Read and draft keys are refused by
default, so a new endpoint is closed to them unless it's opened on purpose. Keys never carry admin rights.

**Smaller API work.** `POST /api/guides` takes all the steps at once, `/g/<id>/guide.md` is a guide as Markdown, and the
API spec now describes sign-in and responses. The response models only document: FastAPI doesn't filter through them, and
a test compares them with real answers.

**Left out.** OAuth, which connectors on claude.ai need. It would also take a server they can reach from the internet.

## 2026-12-17: a real Windows installer

Windows kept deleting `Trailmark.exe`. There are two likely causes. One: the exe was a PyInstaller one-file
build run from Downloads. It unpacks itself into `%TEMP%\_MEI…` on every start, and Downloads and `%TEMP%` are what
Storage Sense and cleanup tools empty. Two, the bigger one: an unsigned app that hooks the keyboard and mouse
globally, takes screenshots and uploads them looks like a keylogger to Defender.

**Installer.** `TrailmarkSetup.exe` (Inno Setup) installs a PyInstaller *folder* build per user into
`%LOCALAPPDATA%\Programs\Trailmark`, which is where per-user apps like VS Code go, with no admin. It can also
install for all users into Program Files. It adds a Start menu entry, start at sign-in (on by default), an
uninstaller in Settings → Apps, and updates in place without signing you out. The exe now has version info, and a
second copy says "already running" instead of adding a second tray icon. CI installs it silently, checks the files
and the Run key, then uninstalls it.

**What it can't fix.** A proper install location doesn't stop Defender. That takes a code-signing certificate, a
false-positive report to Microsoft, or an exclusion pushed by IT. See
[If Windows deletes Trailmark](windows-app.md#if-windows-deletes-trailmark). The portable `Trailmark.exe` is still
attached to releases.

## 2026-12-14: Get the recorder

Installing a recorder meant finding the extension folder in the source or the exe in GitHub Actions. Now the app has
a **Get the recorder** page (top bar, empty library, account page, People intro) with both downloads, the server URL
to copy and the install steps, Windows app first on Windows.

**Extension.** The server image is now built from the repository root so it can carry `extension/`, and
`/download/trailmark-extension.zip` zips it on request into one `trailmark-extension/` folder. The version shown
comes from its `manifest.json`, so it always matches the server.

**Windows app.** It's built on Windows runners and can't go in the Linux image, so `/download/Trailmark.exe`
redirects to `releases/latest/download/Trailmark.exe` (the repo is public). A copy at `<data>/downloads/Trailmark.exe`
wins, for servers without internet; `TRAILMARK_WINDOWS_URL` points somewhere else.

Both download links work without signing in: a browser download can't send the bearer token, and both recorders are
open source anyway. The page itself is for signed-in people.

## 2026-12-10 (night): docs and screenshots caught up

An audit of the docs against v0.3.0 found every feature described, but most screenshots were from before it: the
README's editor and share page had no Guide me, Word, Embed, Pages, History, Comments or Translate, the extension
settings had no blur options, and the blur shot still showed the old **Done blurring** button. Comments,
translation, embeds, folders and the new recording steps had no pictures at all.

**One script for every screenshot.** `docs/screenshots/run.sh` starts a fresh server, a stand-in model and two
sample apps, loads the extension into Chromium under Xvfb, records two real guides, and photographs everything (40
images plus the example PDF). The recordings go through the real extension, so they also test it: the service desk
recording covers a web component, a cross-origin iframe, Ctrl+S, a drag, scrolling and a right-click, with the
requester's details blurred before capture. Racky and the Windows app aren't covered (they need Racky running and a
real PC).

**New pages.** [Getting started](getting-started.md) goes from a fresh server to a shared guide, and
[Troubleshooting](troubleshooting.md) collects the error messages and limits that were spread over the other pages.

## 2026-12-10 (evening): capture gaps in the extension

A second look at capture against Scribe, Tango and iorad found three gaps in the browser extension. All three are
fixed.

**Iframes and web components.** `content.js` now runs in every frame (`all_frames`, `match_about_blank`). Clicks
read the real element from `composedPath()`, so a button inside a shadow root gets its own name, and `change` is
also attached to each open shadow root (it doesn't cross them). Selectors inside components are written as
`host >> inner`, and Guide me follows them. For a step from an iframe, the background worker walks up the frames
(`webNavigation.getFrame`) and asks each parent where its child sits: the child posts a one-time token to its
parent window, and the parent finds the iframe whose `contentWindow` sent it. That works across origins, and
`chrome.runtime.getFrameId` (not in every Chromium) is used when present. Coordinates are shifted onto the tab's
screenshot.

**Blur before capture.** Before each `captureVisibleTab`, `executeScript` runs `__tmMask` in every frame: it finds
matches of the server's patterns (and the person's words) in text nodes and field values, plus `data-private` and
custom selectors, and lays `backdrop-filter` boxes over them in a closed shadow root shown as a manual popover, so
it sits in the top layer above modal dialogs. Two animation frames later the screenshot is taken, and the boxes come
off.

**More inputs.** Right-click (`target.button = "right"`), shortcuts as `key` steps (editing keys inside fields are
ignored), drags (a click waits for its upload, not its screenshot, until the button comes back up; HTML5 drag and
drop is followed through `dragstart`/`dragend`), scrolling (sent when it stops, only after wheel, touch, keys or the
scrollbar, measured from where the area last came to rest because the browser can scroll before the wheel event
reaches the page), range sliders as `select`, and `webNavigation` for typed addresses, bookmarks, Back/Forward
(also in single-page apps) and Reload, plus tab and window switches. The server accepts `drag` and `scroll`, writes
their text and draws an arrow for drags.

Tested end to end in Chromium with the extension loaded: a page with a cross-origin iframe, a web component, a
drag-and-drop board and private text recorded the right 15 steps, with the blur, the iframe click and the drag arrow
in the right places.

## 2026-12-10: closing the gaps with Scribe

Compared Trailmark with Scribe, Tango and iorad, then built everything on the list.

**Search and folders.** `GET /api/guides?q=` matches every word against titles, summaries, step text and tips (SQL
`LIKE` with escaped wildcards; private guides of others stay invisible). Folders are labels with `/` for subfolders;
filtering a folder includes its subfolders.

**Drawing and crop.** Steps have `annotations` (arrows, boxes, text labels) and a `crop`, all as fractions of the
original picture. The render order is blur, click highlight, drawings, crop, so nothing drawn or cropped can uncover
a blurred area, and coordinates never depend on the crop. The editor converts what you drag on a cropped picture back
to original coordinates.

**Find private info.** Tesseract (added to the Docker image) reads each screenshot at 2× (UI text is small). Words are
grouped into lines and matched against patterns (email, phone, card/account, ID, IP, 6+ digit numbers), values typed
in the guide, people's full names from the accounts, and `TRAILMARK_REDACT_WORDS`. Suggestions are shown first;
`TRAILMARK_AUTO_REDACT=true` applies them on upload, before the picture is ever served. On the sample ticket it found
the email, phone, employee ID, IP address and a colleague's name, and nothing else.

**History.** Snapshots of the guide's text, order, blur, drawings and crops, taken before edits at most every 10
minutes and always before deleting a step, replacing a picture, AI polish (just before its first change) or restoring.
Deleting a step now moves its screenshots to `shots/trash/`, so restoring brings them back; deleting the guide
clears them. Up to 200 versions per guide.

**Embeds and views.** `?embed=1` is a compact page that posts its height to the host page. Views are counted per
guide per day when the share page, an embed or a Page is opened.

**Word export, comments, translation, Pages.** `.docx` via python-docx. Comments on guides or steps (anyone who can
see the guide can comment and resolve; the writer or an admin deletes). Translation goes through `ai.chat` (so it
shares the GPU queue) and makes a linked copy: `**labels**` and `` `values` `` stay as they are on screen, drawn text
labels are translated, blur carries over. Pages gather guides, headings and text into one document with its own
link; a guide someone else can't see stays in a shared page they edit, but its title is hidden from them.

**Guide me (extension).** `guide.js` runs on every page. Share pages show the button once the extension marks the
page; the extension fetches `/g/<id>/guide.json`, opens the first page and keeps the walkthrough's position in the
background worker, bound to the tab (and to tabs it opens). Elements are found by recorded selector when its label
still matches (ids are trusted as is), otherwise by label and tag. Clicking, choosing or finishing typing moves on.
Tested end to end in Chromium: recorded a 5-step, 2-page flow with the extension, then followed it with Guide me to
the end.

Bugs caught on the way: the click step advanced on a timer, which lost the step when the click loaded a new page (now
it advances immediately); the drawing toolbar closed after every stroke because the step re-rendered; a Page's table
of contents numbered headings as if they were guides. The existing AI-queue test was flaky (6 of 12 runs failed on
`main` too): the fake model answered before the second person's job had queued, so it now takes 150 ms per call.

Tests: 40 server tests (18 new) plus the browser runs above.

## 2026-12-08: capture modes, user accounts, shared AI, T1000

**Capture modes (Windows app).** The start window now asks what to capture: the whole screen, one app window (picked
from a list of open apps), or a region you drag on a dimmed overlay. Window mode follows the app's own window and its
pop-up menus (the union of the app window and the clicked root window when both belong to the same process), uses
DWM's real frame bounds so shadows aren't captured, and ignores clicks and keys in other apps. Geometry lives in
`capture_geometry.py` (pure Python, 7 tests that run on Linux CI); Win32 calls are in `winapi.py`, smoke-tested on
the Windows runner.

**User accounts instead of one shared key.** SAML wasn't an option, so Trailmark has its own accounts: the server
key is used once as a setup key for the first admin; admins add people and send them a one-time invite link (7 days)
where they choose a password. Passwords are hashed with scrypt; each sign-in (web, Windows app, extension) gets its
own `tm_...` device token, stored only as a SHA-256 hash and listed on the account page so it can be signed out.
Wrong passwords are rate limited per username. Disabling someone or sending a reset link signs them out everywhere.

**Libraries.** Each guide has an owner, a library (`private` or `shared`) and a team label. Private guides are
invisible to everyone else, admins too (they get a 404, not a 403, so titles don't leak). Shared guides are editable
by all; only the author or an admin deletes, and only the author moves a guide between libraries. Teams are only
labels with a filter, because the teams work together. Existing guides were migrated to the shared library and
assigned to the first admin at setup.

**AI for everyone on one GPU.** All model calls go through one `asyncio.Semaphore` (`TRAILMARK_AI_CONCURRENCY=1`).
Polish jobs run step by step, so two people's guides alternate instead of one waiting for the whole other guide; a
test checks the model never runs twice at once and that the calls alternate. Jobs are `queued` until their first
step runs; the editor shows "Waiting for the AI…" or "sharing the AI with N others". Polishing a guide that is
already running returns the same job.

**The GPU is a T1000 8 GB, not an A2000.** Kept `gemma4:e4b` (about 6.6 GB with vision, Q4_K_M) as the default,
with an 8K context, flash attention and a q8 KV cache in `docker-compose.yml` so it fits, `OLLAMA_MAX_LOADED_MODELS=1`,
and `gemma4:e2b` documented as the fallback. Not yet measured on the real card.

**Recorders sign in.** The extension's settings page and the Windows app's settings window take a username and
password, swap them for a device token and drop the password. The extension keeps the token in
`chrome.storage.local` (not `sync`), so it doesn't follow you to other browsers. Both ask where to save
(My guides / Shared).

Tests: 22 server tests (8 new for accounts, libraries and the AI queue), plus an end-to-end Playwright run that
sets up the first admin, invites people through the UI, accepts an invite, checks a colleague can't see private
guides or delete someone else's guide, and signs in through the real extension.

Bugs caught on the way: the admin page's checkboxes picked up the 150px width meant for text inputs; "1 steps".

## 2026-12-07 (evening): blur, written steps, Racky fix

**Blur private information.** New **Blur area** mode in the editor: drag boxes over a screenshot. Boxes are stored
as fractions of the image and applied on the server (pixelate, then Gaussian blur) into a separate `.r.jpg`; the
highlighted `.a.jpg` is rebuilt from that. All outputs (share page, exports, AI polish, Racky) go through one
function, `images.served_file`, which never falls back to the original once a step has blur boxes; a test checks
that even when the derived files are missing. Verified end to end: the blurred picture is what reached Racky.

**Written steps and replacement pictures.** **+ Step below** inserts a step you write yourself (positions are
fractional, so inserting doesn't renumber everything); **Replace picture / Add picture** uploads any image.

**Drag to reorder** now starts only from the step number. Before, dragging on the screenshot to draw a blur box
would have picked up the whole step.

**Racky fix (branch on the Racky repo).** Racky's public doc pages add `# <title>` to notes that don't start with a
heading, and they put it *in front of* the front matter, which then rendered as plain text. Fixed by adding the
heading after the front matter (`withTitleHeading` in `web/src/props.ts`), with tests; Racky's full suite (138
tests) and typecheck pass. Merged into Racky `main` as `5ff904a` (fast-forward) on request.

Also fixed while refactoring: in the Racky publisher, a local variable named `images` hid the new `images` module.
The existing Racky tests caught it straight away.

## 2026-12-07 (afternoon): docs, Racky, hardening

**Racky integration.** Read Racky's `docs/API.md` (v0.23.0) and built publishing against it: a guide becomes a
`kind: guide` note with screenshots as attachments, in a notebook (`guides` by default, created if missing). A
background loop pushes edits once a guide has been quiet for 20 s. Conflicts are detected with the note's `version`:
if it moved since Trailmark last wrote it, sync pauses and the editor asks before overwriting. Tested end to end
against a real Racky server run locally (note, attachments, public doc-site page, history), plus a fake Racky in the
unit tests.

- Racky's public doc-site pages print YAML front matter as plain text (the app view shows it as properties). So
  Trailmark doesn't send front matter, and doesn't repeat the title as a heading. Worth fixing in Racky's public
  page renderer.

**Docs with real screenshots.** Recorded a sample "Harbor HR · Request time off" form with the extension in headless
Chrome, then captured every screen with Playwright. Recording a realistic flow found four bugs:

1. **Date fields made 4 steps each.** `<input type=date>` fires `change` for every segment typed. Fixed twice over:
   the extension no longer flushes date/time fields on `change` (it waits for the field to lose focus), and the
   server merges consecutive `type`/`select` events on the same field.
2. **Screenshots lagged behind the action.** Uploads and screenshots shared one queue, so a slow upload delayed the
   next screenshot, and the checkbox step showed the page *after* submitting. Screenshots now have their own queue,
   and the events from one action (finish typing + the click that left the field) share a single screenshot, which
   halves screenshot calls (Chrome allows about 2 a second).
3. **Dropdown choices were dropped** when the `change` event wasn't "trusted" (scripted). The check was unnecessary
   and is gone.
4. **Upgrading the database broke new guides.** The Racky columns were added by migration, but `INSERT INTO guides
   VALUES (...)` listed 7 values for what was now 14 columns. Inserts now name their columns, and
   `test_migration_from_first_release` covers it.

Also: the editor toolbar wrapped awkwardly (Delete guide moved to the top right), the highlight dimming was too
dark (lightened), and the server now uses FastAPI's lifespan handler.

**Tests and CI.** `server/tests/test_api.py` (12 tests: auth, auto-generated token, merging, password privacy,
editing, exports, highlight, AI polish + undo with a fake model, DB migration, Racky publish/update/conflict/unlink,
re-creating a deleted note, the sync queue). GitHub Actions runs them on every push, checks the extension scripts
parse, and builds the Docker image.

**Not tested yet:** `Trailmark.exe` on a real Windows PC, and the Docker stack on the real GPU box.

### How the screenshots were made

1. Run the server locally (`TRAILMARK_DATA=/tmp/tm uvicorn app.main:app --port 8099`), a stand-in Ollama that
   answers instantly, and Racky (`npm run dev` in the racky repo, with the web app built).
2. Load `extension/` into Chrome with Playwright (`--load-extension`), start a recording from the extension's own
   message API, click through the sample form, stop.
3. Screenshot the editor, share page, and Racky; export the PDF with `page.pdf()`.

AI-polish screenshots show only the button and progress bar, because the stand-in model's text isn't real output.

## 2026-12-07 (morning): first build

- Chose a self-hosted server (the person has an 8 GB NVIDIA card, first given as an RTX A2000, later corrected to a T1000, on Proxmox → Debian → CasaOS), a **Windows .exe
  recorder** (they asked for one) and a **browser extension** (cleaner steps for web apps).
- **Server:** Python + FastAPI + SQLite, screenshots on disk, highlight drawn with Pillow. Step text is written by
  the server from raw events, so both recorders share the same wording.
- **AI:** swappable provider. Ollama by default with `gemma4:e4b` (fits 8 GB, reads screenshots); `qwen3:8b` for
  text-only; Claude API (`claude-sonnet-5-5`) optional.
- **Windows app:** pynput hooks + UI Automation for control names + mss for screenshots + pystray tray icon, built
  by GitHub Actions with PyInstaller.
- **Deploy:** Dockerfile + docker-compose with GPU Ollama and a one-shot model pull, CasaOS metadata, data under
  `/DATA/AppData/trailmark`.
- Code mirrored to the person's Forgejo via a pull mirror (instructions in the README).
