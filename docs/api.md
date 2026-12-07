# API

Interactive docs: `http://<server>:8080/api/docs`. All `/api` calls need `Authorization: Bearer <TRAILMARK_TOKEN>`.
Share pages under `/g/<share_id>` are public.

## Recording

| Method | Path | |
|---|---|---|
| GET | `/api/ping` | Check the token; returns the AI provider |
| POST | `/api/guides` | `{ title, start_url? }` → new guide |
| POST | `/api/guides/{id}/steps` | multipart: `event` (JSON) + `screenshot` (JPEG). The server writes the step text |

`event` fields: `kind` (`click`, `type`, `select`, `key`, `navigate`), `target` `{ label, role, tag, selector, rect: {x,y,w,h}, checked?, field_type? }`,
`click_x`, `click_y`, `vw`, `vh` (screenshot coordinates are CSS pixels of a `vw`×`vh` view), `value`, `pressed_enter`,
`url`, `page_title`, optional `text` to set the step text yourself.

A `type`/`select` event for the same `selector` as the previous click/type step (within 3 minutes) updates that step
instead of adding one.

## Editing

| Method | Path | |
|---|---|---|
| GET | `/api/guides` | Library |
| GET / PATCH / DELETE | `/api/guides/{id}` | `PATCH { title?, description? }` |
| PATCH / DELETE | `/api/steps/{id}` | `PATCH { text?, tip?, highlight?, redactions? }`. `redactions` is the full list of blur boxes, as fractions of the image: `[{ x, y, w, h }]` |
| PUT | `/api/steps/{id}/screenshot` | multipart `screenshot` (any image): replace the picture |
| POST | `/api/guides/{id}/steps/manual` | `{ text, after? }`: a written step, after step `after` (or at the end) |
| PUT | `/api/guides/{id}/order` | `{ step_ids: [...] }` |
| PUT | `/api/guides/{id}/bulk` | `{ title?, description?, steps: [{ id, text, tip }] }` |
| POST | `/api/guides/{id}/polish` | Start AI polish → job; `GET /api/jobs/{job_id}` for progress (`before` holds the undo data) |
| GET | `/api/integrations` | `{ ai, racky }` |
| POST / DELETE | `/api/guides/{id}/racky` | Publish (`{ force? }`; 409 if edited in Racky) / unlink |

## Public

| Path | |
|---|---|
| `/g/{share_id}` | Guide page (`?print=1` opens the print dialog) |
| `/g/{share_id}/img/{step_id}.jpg` | Screenshot (highlighted unless turned off) |
| `/g/{share_id}/export.html` | Self-contained HTML download |
| `/g/{share_id}/export.md.zip` | Markdown + images |
