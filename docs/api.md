# API

Interactive docs: `http://<server>:8080/api/docs` (press **Authorize** and paste a key). The spec at
`/api/openapi.json` describes sign-in, every request and every response, so AI tools and code generators can use it.

All `/api` calls need `Authorization: Bearer <key>`:

| Key | From | Can do |
|---|---|---|
| `tmk_...` | An API key from your account page | What its access allows: `read`, `draft` or `write` ([details](ai-assistants.md#api-keys)). Use this for scripts and AI tools |
| `tm_...` | `POST /api/auth/login` | Everything you can. Used by the recorders and the editor |
| The server key | `TRAILMARK_TOKEN` | Acts as an admin that sees every guide. Only for setup |

A key that isn't allowed to make a call gets a 403 that says why. Share pages under `/g/<share_id>` are public.
AI assistants connect to `/mcp`, see [AI assistants](ai-assistants.md).

## Create a whole guide

```bash
curl http://<server>:8080/api/guides -H "Authorization: Bearer tmk_..." -H "Content-Type: application/json" -d '{
  "title": "Unlock an account", "description": "When someone is locked out", "folder": "Accounts",
  "steps": [
    { "text": "Open **Users**" },
    { "text": "Click **Unlock**", "tip": "It takes a minute to work.", "image": "<base64 PNG, JPEG or WebP>" }
  ]}'
```

Up to 200 steps. `image` is optional. If any part is wrong, nothing is created and the error says which step.

## Accounts

| Method | Path | |
|---|---|---|
| GET | `/api/auth` | Public. `{ setup_needed }` |
| POST | `/api/auth/setup` | Public, once. `{ setup_key, username, password, display_name?, team? }` → first admin + token |
| POST | `/api/auth/login` | Public. `{ username, password, device }` → `{ user, token }`. 8 wrong passwords in 5 minutes locks for a while |
| POST | `/api/auth/logout` | Revokes the token used for the call |
| GET / POST | `/api/auth/invite/{code}` | Public. Who the invite is for / `{ password, device? }` sets the password and signs in |
| GET | `/api/me` | You, plus your signed-in `devices` |
| PUT | `/api/me/password` | `{ current, password }` → `{ ok, signed_out }`. Signs out your other devices |
| DELETE | `/api/me/devices/{id}` | Sign out one device |
| GET / POST | `/api/keys` | Your API keys / `{ name, access: read\|draft\|write, expires_in_days? }` → the key, shown once. Not callable with an API key |
| DELETE | `/api/keys/{id}` | Revoke an API key |
| GET / POST | `/api/admin/users` | Admin. List / `{ username, display_name?, team?, is_admin? }` → `{ user, invite_url }` |
| PATCH | `/api/admin/users/{id}` | Admin. `{ display_name?, team?, is_admin?, disabled? }`. Disabling signs them out everywhere |
| POST | `/api/admin/users/{id}/invite` | Admin. New invite / password-reset link; signs them out everywhere |
| GET / POST | `/api/admin/users/{id}/handover` | Admin, disabled people only (409 otherwise). What they own / `{ to }` gives it all to that user |
| GET | `/api/teams` | Team names in use |

## Recording

| Method | Path | |
|---|---|---|
| GET | `/api/ping` | Check the token; returns the AI provider, `user` and `access` (`full`, or the API key's access) |
| POST | `/api/guides` | `{ title, description?, start_url?, library?, team?, folder?, steps? }` → new guide. `library` is `private` (default) or `shared`; `team` defaults to yours |
| POST | `/api/guides/{id}/steps` | multipart: `event` (JSON) + `screenshot` (JPEG). The server writes the step text |

`event` fields: `kind` (`click`, `type`, `select`, `key`, `navigate`), `target` `{ label, role, tag, selector, rect: {x,y,w,h}, checked?, field_type? }`,
`click_x`, `click_y`, `vw`, `vh` (screenshot coordinates are CSS pixels of a `vw`×`vh` view), `value`, `pressed_enter`,
`url`, `page_title`, optional `text` to set the step text yourself.

A `type`/`select` event for the same `selector` as the previous click/type step (within 3 minutes) updates that step
instead of adding one.

## Editing

| Method | Path | |
|---|---|---|
| GET | `/api/guides` | `?library=private\|shared&team=...&folder=...&q=...`. Shared guides plus your own private ones. `q` searches titles, summaries, steps and tips (every word must match); `folder` includes subfolders; `check_due=true` keeps guides whose check is due |
| GET | `/api/folders` | Folder names in use on guides you can see |
| GET / PATCH / DELETE | `/api/guides/{id}` | `PATCH { title?, description?, team?, folder?, library? }`. Only the author moves a guide between libraries; only the author or an admin deletes it, which moves it to the trash. Someone else's private guide is a 404 |
| PUT | `/api/guides/{id}/link` | `{ on }` turns the share link off or on; `{ replace: true }` makes a new link and stops the old one. Author, or an admin for shared guides. The guide's `link_on` says which it is. `PUT /api/pages/{id}/link` does the same for a Page |
| PUT | `/api/guides/{id}/review` | `{ days }`: ask for a check every so many days (0 = never) → the guide, with `review_due` and `check_due` |
| POST | `/api/guides/{id}/reviewed` | Mark as checked now; the next check is `review_days` later |
| GET | `/api/trash` | `{ days, guides }`: deleted guides you can restore |
| POST / DELETE | `/api/trash/{id}/restore`, `/api/trash/{id}` | Restore / remove for good |
| PATCH / DELETE | `/api/steps/{id}` | `PATCH { text?, tip?, highlight?, redactions?, annotations?, crop?, clear_crop? }`. `redactions` is the full list of blur boxes, as fractions of the original image: `[{ x, y, w, h }]`. `annotations` is the full list of drawings: `{ type: "box", x, y, w, h }`, `{ type: "arrow", x1, y1, x2, y2 }` or `{ type: "text", x, y, text }`, each with `color` (`orange`, `red`, `blue`, `green`, `black`). `crop` is `{ x, y, w, h }` |
| PUT | `/api/steps/{id}/screenshot` | multipart `screenshot` (any image): replace the picture |
| POST | `/api/guides/{id}/steps/manual` | `{ text, after? }`: a written step, after step `after` (or at the end) |
| PUT | `/api/guides/{id}/order` | `{ step_ids: [...] }` |
| PUT | `/api/guides/{id}/bulk` | `{ title?, description?, steps: [{ id, text, tip }] }` |
| POST | `/api/guides/{id}/polish` | Start AI polish → job (`status` `queued` → `running` → `done`/`error`, `others` = other guides sharing the AI). Polishing a guide that is already running returns that job. `GET /api/jobs/{job_id}` for progress (`before` holds the undo data) |
| POST | `/api/guides/{id}/redact/suggest` | OCR every screenshot → `{ steps: [{ step_id, boxes: [{ x, y, w, h, reason, text }] }], total }`. Changes nothing; send accepted boxes as `redactions` |
| GET | `/api/privacy` | `{ ocr, auto }`: whether text recognition is installed and automatic blur is on |
| POST | `/api/guides/{id}/translate` | `{ language }` → job (as polish). Creates or updates a linked copy; the job's `guide_id` is the copy |
| GET | `/api/guides/{id}/stats` | Views: `{ total, last_30_days, days: [{ day, views }] }` |
| GET | `/api/guides/{id}/versions` | Saved versions, newest first |
| POST | `/api/guides/{id}/versions/{version_id}/restore` | Restore one (the current state is saved first) |
| GET / POST | `/api/guides/{id}/comments` | List / `{ body, step_id? }` |
| PATCH / DELETE | `/api/comments/{id}` | `{ resolved }` / delete (writer or admin) |
| GET / POST | `/api/pages` | Pages you can see / `{ title, description?, library?, items? }` |
| GET / PATCH / DELETE | `/api/pages/{id}` | `items` is the whole list: `{ type: "heading" \| "text", text }` or `{ type: "guide", guide_id }` |
| GET | `/api/integrations` | `{ ai, racky }` |
| GET | `/api/downloads` | `{ server_url, windows: { url, from_server, size, portable_url, portable_from_server }, extension: { url, version } \| null }` for **Get the recorder** |
| POST / DELETE | `/api/guides/{id}/racky` | Publish (`{ force? }`; 409 if edited in Racky) / unlink |

`image_url`, `cover_url` and the guide's `downloads` (`view`, `pdf`, `export.docx`, `export.html`, `export.md.zip`) are
signed addresses that work without the token for one to two days, also when the share link is off. Don't store them.

## Public

These answer 404 when the link is off, replaced, or the guide is in the trash.

| Path | |
|---|---|
| `/g/{share_id}` | Guide page (`?print=1` opens the print dialog, `?embed=1` is the compact view for iframes) |
| `/g/{share_id}/guide.json` | The guide as data, for Guide me. Page addresses come without sign-in details, tokens and emails, and a button's recorded name is left out once the step's text no longer shows it |
| `/g/{share_id}/guide.md` | The guide as plain Markdown, with links to the screenshots |
| `/g/{share_id}/export.docx` | Word document |
| `/p/{share_id}` | A Page (`?print=1` opens the print dialog) |
| `/g/{share_id}/img/{step_id}.jpg` | Screenshot (highlighted unless turned off) |
| `/g/{share_id}/export.html` | Self-contained HTML download |
| `/g/{share_id}/export.md.zip` | Markdown + images |
| `/download/trailmark-extension.zip` | The browser extension this server was built with |
| `/download/TrailmarkSetup.exe` | The Windows installer: `<data>/downloads/TrailmarkSetup.exe` if present, otherwise a redirect to the latest release |
| `/download/Trailmark.exe` | The portable Windows app, the same way |
