"""Publish guides to Racky (self-hosted notes and doc sites) and keep them in sync.

A published guide becomes one Racky note of kind "guide" in a notebook (default slug "guides"), with each
step's screenshot uploaded as an attachment. Trailmark is the source of truth: edits here are pushed to the
same note, so Racky's history keeps every version. If someone edits the note in Racky, automatic sync stops
for that guide and the editor asks before overwriting.
"""
import asyncio
import hashlib
import json
import os
import re
import time

import httpx

from . import db

URL = os.environ.get("RACKY_URL", "").rstrip("/")
TOKEN = os.environ.get("RACKY_TOKEN", "").strip()
NOTEBOOK = os.environ.get("RACKY_NOTEBOOK", "guides").strip()
NOTEBOOK_TITLE = os.environ.get("RACKY_NOTEBOOK_TITLE", "Guides").strip()
VISIBILITY = os.environ.get("RACKY_VISIBILITY", "private").strip()   # for a new notebook: private | shared | public
TAGS = os.environ.get("RACKY_TAGS", "trailmark").split()
AUTO_SYNC = os.environ.get("RACKY_AUTO_SYNC", "true").lower() in ("1", "true", "yes")
QUIET_SECONDS = 20  # wait until nobody has edited the guide for this long before syncing


class RackyError(Exception):
    pass


def enabled() -> bool:
    return bool(URL and TOKEN)


def info() -> dict:
    return {"enabled": enabled(), "url": URL or None, "notebook": NOTEBOOK if enabled() else None,
            "auto_sync": AUTO_SYNC}


def _client() -> httpx.AsyncClient:
    return httpx.AsyncClient(base_url=f"{URL}/api", timeout=60,
                             headers={"Authorization": f"Bearer {TOKEN}", "X-Racky-Source": "import"})


async def _check(r: httpx.Response) -> dict:
    if r.status_code >= 400:
        try:
            msg = r.json().get("message") or r.text
        except Exception:
            msg = r.text
        raise RackyError(f"Racky {r.status_code}: {msg[:300]}")
    return r.json() if r.content else {}


async def _notebook(c: httpx.AsyncClient) -> dict:
    r = await c.get(f"/notebooks/{NOTEBOOK}")
    if r.status_code == 404:
        r = await c.post("/notebooks", json={"title": NOTEBOOK_TITLE, "slug": NOTEBOOK, "visibility": VISIBILITY,
                                             "description": "Step-by-step guides recorded with Trailmark."})
    return await _check(r)


def _slug(title: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", title.lower()).strip("-")[:60] or "guide"


def _img_file(step: dict):
    if not step["has_shot"]:
        return None
    a = db.shot_path(step["id"], True)
    if step["highlight"] and a.exists():
        return a
    p = db.shot_path(step["id"])
    return p if p.exists() else None


def to_markdown(g: dict, images: dict, edit_url: str) -> str:
    """Racky markdown: summary, then numbered steps with screenshots. Racky shows the note title itself, and its
    public doc-site pages print front matter as text, so neither a heading nor front matter is added."""
    out = []
    if g.get("description"):
        out += [g["description"], ""]
    for i, s in enumerate(g["steps"], 1):
        out.append(f"{i}. {s['text']}")
        if s.get("tip"):
            out += ["", f"   > **Tip:** {s['tip']}"]
        att = images.get(s["id"])
        if att:
            out += ["", f"   ![Step {i}](/api/attachments/{att['id']})"]
        out.append("")
    tags = " ".join(f"#{t.lstrip('#')}" for t in TAGS if t)
    footer = "Recorded with Trailmark" + (f" · [Edit in Trailmark]({edit_url})" if edit_url else "")
    out += ["---", "", f"_{footer}_" + (f" {tags}" if tags else ""), ""]
    return "\n".join(out)


async def publish(guide_id: str, public_url: str = "", force: bool = False) -> dict:
    """Create or update the guide's Racky note. Returns the guide's Racky state."""
    if not enabled():
        raise RackyError("Racky is not set up (RACKY_URL and RACKY_TOKEN)")
    g = db.get_guide(guide_id)
    if not g:
        raise RackyError("Guide not found")
    snapshot = g["updated_at"]
    edit_url = f"{public_url}/app/#/guide/{g['id']}" if public_url else ""
    try:
        async with _client() as c:
            nb = await _notebook(c)
            note = None
            if g.get("racky_note_id"):
                r = await c.get(f"/notes/{g['racky_note_id']}")
                if r.status_code == 200:
                    note = r.json()
                    if note.get("deletedAt"):
                        note = None  # trashed in Racky: start a fresh note
                    elif (not force and g.get("racky_version") is not None
                          and note["version"] != g["racky_version"]):
                        raise RackyError("edited_in_racky")
                elif r.status_code != 404:
                    await _check(r)
            if note is None:
                note = await _check(await c.post("/notes", json={
                    "notebookId": nb["id"], "title": g["title"], "slug": _slug(g["title"]) + "-" + g["id"][:6],
                    "kind": "guide", "content": f"# {g['title']}\n\nPublishing from Trailmark…\n"}))
                note = note.get("note", note)
                g["racky_images"] = "{}"

            # Upload only screenshots that changed since the last publish.
            old = json.loads(g.get("racky_images") or "{}")
            images, stale = {}, []
            for i, s in enumerate(g["steps"], 1):
                f = _img_file(s)
                if not f:
                    continue
                data = f.read_bytes()
                digest = hashlib.sha1(data).hexdigest()
                prev = old.get(s["id"])
                if prev and prev["hash"] == digest:
                    images[s["id"]] = prev
                    continue
                att = await _check(await c.post(f"/notes/{note['id']}/attachments",
                                                params={"filename": f"step-{i:02d}.jpg"}, content=data,
                                                headers={"Content-Type": "image/jpeg"}))
                images[s["id"]] = {"id": att["id"], "hash": digest}
                if prev:
                    stale.append(prev["id"])
            stale += [v["id"] for k, v in old.items() if k not in images]

            content = to_markdown(g, images, edit_url)
            res = await _check(await c.patch(f"/notes/{note['id']}", json={
                "title": g["title"], "content": content, "kind": "guide"}))
            note = res.get("note", res)
            for att_id in stale:
                await c.delete(f"/attachments/{att_id}")

        url = f"{URL}/n/{note['id']}"
        # Public notebooks are doc sites: the page lives at /<notebook>/<note>.
        public = f"{URL}/{nb['slug']}/{note['slug']}" if nb.get("visibility") == "public" else None
        db.set_racky(guide_id, note_id=note["id"], version=note["version"], synced_at=snapshot, url=url,
                     public_url=public, error=None, images=json.dumps(images))
        return state(guide_id)
    except RackyError as e:
        db.set_racky(guide_id, error=str(e), synced_at=snapshot)
        raise
    except httpx.HTTPError as e:
        db.set_racky(guide_id, error=f"Can't reach Racky: {e}")
        raise RackyError(f"Can't reach Racky at {URL}: {e}")


def state(guide_id: str) -> dict:
    g = db.get_guide(guide_id, with_steps=False) or {}
    return {"note_id": g.get("racky_note_id"), "url": g.get("racky_url"), "public_url": g.get("racky_public_url"),
            "synced_at": g.get("racky_synced_at"),
            "error": g.get("racky_error"), "pending": bool(g.get("racky_note_id")) and
            (g.get("updated_at") or 0) > (g.get("racky_synced_at") or 0)}


async def unlink(guide_id: str):
    """Stop syncing. The Racky note stays where it is."""
    db.set_racky(guide_id, note_id=None, version=None, synced_at=None, url=None, public_url=None, error=None,
                 images="{}")


async def sync_loop(public_url: str):
    """Push edits of published guides to Racky in the background."""
    while True:
        await asyncio.sleep(10)
        if not (enabled() and AUTO_SYNC):
            continue
        for gid in db.guides_needing_sync(QUIET_SECONDS):
            try:
                await publish(gid, public_url)
            except RackyError as e:
                print(f"Racky sync for {gid} skipped: {e}", flush=True)
            except Exception as e:  # never let one guide stop the loop
                print(f"Racky sync for {gid} failed: {e!r}", flush=True)
