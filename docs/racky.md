# Racky integration

[Racky](https://github.com/Spacegoose02/racky) is the self-hosted notebook and doc-site server. Trailmark records
guides; Racky is where they live for the team:

- Each guide becomes a Racky note of kind **guide**, with every screenshot uploaded as an attachment.
- In a **public** notebook the guides form a doc site (themes, versions, custom domain, search).
- Racky's **Ask your notes** can answer "how do I request time off?" from the guides, with citations.
- Edits in Trailmark (including AI polish) sync to the same note, so Racky's history keeps every version.

![Guide in Racky](images/racky-note.png)

As a page of a public doc site:

![Guide on a Racky doc site](images/racky-site.png)

## Set up

1. In Racky: **Settings → API tokens → New token**, scope **write**. Copy the `rk_...` token.
2. In Trailmark's `.env`:
   ```
   RACKY_URL=https://notes.example.com      # your Racky address
   RACKY_TOKEN=rk_...
   RACKY_NOTEBOOK=guides                    # slug; created on first publish if missing
   RACKY_VISIBILITY=public                  # for a NEW notebook: private | shared | public (public = doc site)
   ```
3. `docker compose up -d`.

The editor now shows a Racky row under the toolbar:

![Racky controls in the editor](images/editor-racky.png)

| Control | |
|---|---|
| **Publish to Racky** | First publish: creates the note (and the notebook if needed) |
| **Open note** / **Doc site page** | Links to the note in Racky, and to its public page when the notebook is public |
| **In sync** / **Changes sync shortly** | After you edit, Trailmark waits until you've stopped for 20 seconds, then updates the note |
| **Publish now** | Sync immediately |
| **Unlink** | Stop syncing. The note stays in Racky |

## How sync works

- Only changed screenshots are uploaded again; replaced ones are deleted from Racky.
- Trailmark is the source of truth for a guide's text. If someone edits the note **in Racky**, Trailmark notices
  (the note's version moved) and pauses sync for that guide: the row says *Edited in Racky, sync paused*.
  **Publish now** then asks before overwriting. Racky's history keeps the hand-edited version either way.
- If the note is deleted or trashed in Racky, the next publish makes a new one.
- Notes are tagged `#trailmark` (change with `RACKY_TAGS`) and end with an **Edit in Trailmark** link (set
  `TRAILMARK_PUBLIC_URL` for it to point at the right address).
- `RACKY_AUTO_SYNC=false` turns background sync off; publish by hand.

## What a note looks like

```markdown
How to book vacation or other leave so your manager can approve it.

1. Go to **Harbor HR · Time off**

   ![Step 1](/api/attachments/01a2…)

6. Check **I've arranged cover for my shifts**

   > **Tip:** Your manager can see who is covering in the team calendar.

   ![Step 6](/api/attachments/01a2…)
---

_Recorded with Trailmark · [Edit in Trailmark](http://192.168.1.50:8080/app/#/guide/…)_ #trailmark
```

The note's title is the guide title; Racky shows it, so the content has no heading. Front matter isn't used because
Racky 0.23's public pages print it as text when a note has no heading. That is fixed on the Racky branch
[`fix/public-page-front-matter`](https://github.com/Spacegoose02/racky/compare/main...fix/public-page-front-matter);
with it, front matter shows as a properties table:

![Front matter on a Racky public page, fixed](images/racky-front-matter-fixed.png)

Blurred areas are applied before upload, so Racky only ever receives the blurred picture:

![Blurred step on the Racky doc site](images/racky-blurred-step.png)

## Racky API calls used

`GET/POST /api/notebooks`, `POST /api/notes`, `GET/PATCH /api/notes/:id`, `POST /api/notes/:id/attachments`,
`DELETE /api/attachments/:id`, with `X-Racky-Source: import`. Tested against Racky 0.23.0.
