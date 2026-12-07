# Dev log

What was built, why, and what broke along the way. Newest first.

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

- Chose a self-hosted server (the person has an RTX A2000 8 GB on Proxmox → Debian → CasaOS), a **Windows .exe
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
