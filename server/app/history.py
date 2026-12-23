"""Version history for guides: snapshots of the text, order, blur boxes, drawings and crops of every step.

A snapshot is taken before a change when the last one is more than CHECKPOINT_EVERY seconds old, and always
before big changes (AI polish, translation, restoring). Restoring brings back deleted steps and replaced pictures:
deleting a step moves its screenshots to shots/trash/, and replacing a picture keeps the old one there as
<step>.<shot_id>.jpg. Blur added to a picture after the snapshot stays on, because the older version would
otherwise show what someone has since hidden.
"""
import json
import shutil
import time

from . import db, images

CHECKPOINT_EVERY = 600
KEEP = 200
STEP_COLS = ("id", "position", "kind", "text", "tip", "highlight", "target", "click_x", "click_y", "vw", "vh", "url",
             "page_title", "has_shot", "created_at", "redactions", "annotations", "crop", "shot_id")
SUFFIXES = (".jpg", ".a.jpg", ".r.jpg")


def trash_dir():
    d = db.SHOTS_DIR / "trash"
    d.mkdir(exist_ok=True)
    return d


def trash_shots(step_id: str):
    for suf in SUFFIXES:
        p = db.SHOTS_DIR / f"{step_id}{suf}"
        if p.exists():
            shutil.move(p, trash_dir() / p.name)


def untrash_shots(step_id: str) -> bool:
    found = False
    for suf in SUFFIXES:
        p = trash_dir() / f"{step_id}{suf}"
        if p.exists():
            shutil.move(p, db.SHOTS_DIR / p.name)
            found = found or suf == ".jpg"
    return found


def _kept_picture(step_id: str, shot_id: str):
    return trash_dir() / f"{step_id}.{shot_id or 'first'}.jpg"


def keep_picture(step: dict):
    """Put a step's original picture aside before another one takes its place."""
    p = db.shot_path(step["id"])
    if step["has_shot"] and p.exists():
        shutil.move(p, _kept_picture(step["id"], step["shot_id"]))


def purge_trash(step_ids):
    for sid in step_ids:
        for p in trash_dir().glob(f"{sid}.*"):
            p.unlink()


def _snapshot(guide_id: str) -> dict | None:
    with db.conn() as c:
        g = c.execute("SELECT title, description, folder, team FROM guides WHERE id=?", (guide_id,)).fetchone()
        if not g:
            return None
        steps = [{k: r[k] for k in STEP_COLS}
                 for r in c.execute("SELECT * FROM steps WHERE guide_id=? ORDER BY position", (guide_id,))]
    return {"guide": dict(g), "steps": steps}


def checkpoint(guide_id: str, user_id: str | None, reason: str, force: bool = False) -> str | None:
    """Save the guide as it is now, unless a recent snapshot already covers it."""
    with db.conn() as c:
        last = c.execute("SELECT created_at, data FROM guide_versions WHERE guide_id=? ORDER BY created_at DESC LIMIT 1",
                         (guide_id,)).fetchone()
    if last and not force and time.time() - last["created_at"] < CHECKPOINT_EVERY:
        return None
    snap = _snapshot(guide_id)
    if not snap or not snap["steps"] and not snap["guide"]["description"]:
        return None
    data = json.dumps(snap)
    if last and last["data"] == data:
        return None  # nothing changed since the last snapshot
    vid = db.new_id()
    with db.conn() as c:
        c.execute("INSERT INTO guide_versions (id, guide_id, created_at, user_id, reason, data) VALUES (?,?,?,?,?,?)",
                  (vid, guide_id, time.time(), user_id, reason, data))
        c.execute("""DELETE FROM guide_versions WHERE guide_id=? AND id NOT IN
                     (SELECT id FROM guide_versions WHERE guide_id=? ORDER BY created_at DESC LIMIT ?)""",
                  (guide_id, guide_id, KEEP))
    return vid


def list_versions(guide_id: str) -> list[dict]:
    with db.conn() as c:
        rows = c.execute("""SELECT v.id, v.created_at, v.reason, v.data, u.display_name AS by
                            FROM guide_versions v LEFT JOIN users u ON u.id=v.user_id
                            WHERE v.guide_id=? ORDER BY v.created_at DESC""", (guide_id,)).fetchall()
    out = []
    for r in rows:
        d = json.loads(r["data"])
        out.append({"id": r["id"], "created_at": r["created_at"], "reason": r["reason"], "by": r["by"],
                    "title": d["guide"]["title"], "step_count": len(d["steps"]),
                    "steps": [s["text"] for s in d["steps"]][:50]})
    return out


def _later_blur(guide_id: str, since: float) -> dict:
    """The newest blur boxes of each picture in the versions saved from `since` on: {(step id, shot id): boxes}."""
    with db.conn() as c:
        rows = c.execute("SELECT data FROM guide_versions WHERE guide_id=? AND created_at>=? ORDER BY created_at",
                         (guide_id, since)).fetchall()
    return {(s["id"], s.get("shot_id", "")): json.loads(s["redactions"] or "[]")
            for r in rows for s in json.loads(r["data"])["steps"]}


def restore(guide_id: str, version_id: str, user_id: str | None) -> bool:
    with db.conn() as c:
        row = c.execute("SELECT data, created_at FROM guide_versions WHERE id=? AND guide_id=?",
                        (version_id, guide_id)).fetchone()
    if not row:
        return False
    snap = json.loads(row["data"])
    checkpoint(guide_id, user_id, "Before restoring an older version", force=True)
    keep = {s["id"] for s in snap["steps"]}
    now = {s["id"]: s for s in db.get_guide(guide_id)["steps"]}
    current = set(now)
    blur = _later_blur(guide_id, row["created_at"])
    blur.update({(s["id"], s["shot_id"]): s["redactions"] for s in now.values()})
    for sid in current - keep:
        trash_shots(sid)
    with db.conn() as c:
        c.execute(f"DELETE FROM steps WHERE guide_id=? AND id NOT IN ({','.join('?' * len(keep)) or 'NULL'})",
                  (guide_id, *keep))
        for s in snap["steps"]:
            s = {"shot_id": "", **s}
            if s["id"] in current:
                live = now[s["id"]]["shot_id"]
                if live != s["shot_id"]:
                    keep_picture(now[s["id"]])
            else:
                untrash_shots(s["id"])
                live = _shown_when_deleted(guide_id, s["id"])
                if live != s["shot_id"] and db.shot_path(s["id"]).exists():
                    shutil.move(db.shot_path(s["id"]), _kept_picture(s["id"], live))
            if live != s["shot_id"] and _kept_picture(s["id"], s["shot_id"]).exists():
                shutil.move(_kept_picture(s["id"], s["shot_id"]), db.shot_path(s["id"]))
            s["has_shot"] = int(bool(s["has_shot"]) and db.shot_path(s["id"]).exists())
            boxes = json.loads(s["redactions"] or "[]")
            s["redactions"] = json.dumps(boxes + [b for b in blur.get((s["id"], s["shot_id"]), []) if b not in boxes])
            cols = {k: s[k] for k in STEP_COLS}
            c.execute(f"""INSERT INTO steps (guide_id, {', '.join(cols)}) VALUES (?, {', '.join('?' * len(cols))})
                          ON CONFLICT(id) DO UPDATE SET {', '.join(f'{k}=excluded.{k}' for k in cols if k != 'id')}""",
                      (guide_id, *cols.values()))
        g = snap["guide"]
        c.execute("UPDATE guides SET title=?, description=?, folder=?, team=?, updated_at=? WHERE id=?",
                  (g["title"], g["description"], g.get("folder", ""), g.get("team", ""), time.time(), guide_id))
    for s in db.get_guide(guide_id)["steps"]:
        images.render(s)
    return True


def _shown_when_deleted(guide_id: str, step_id: str) -> str:
    """The shot_id a deleted step had last. Deleting always saves a version first, so the newest one has it."""
    with db.conn() as c:
        rows = c.execute("SELECT data FROM guide_versions WHERE guide_id=? ORDER BY created_at DESC", (guide_id,))
        for r in rows:
            for s in json.loads(r["data"])["steps"]:
                if s["id"] == step_id:
                    return s.get("shot_id", "")
    return ""


def step_ids_ever(guide_id: str) -> set[str]:
    """Every step id, now or in any snapshot (to clean up the trash when a guide is deleted)."""
    with db.conn() as c:
        now = {r[0] for r in c.execute("SELECT id FROM steps WHERE guide_id=?", (guide_id,))}
        rows = c.execute("SELECT data FROM guide_versions WHERE guide_id=?", (guide_id,)).fetchall()
    return now | {s["id"] for r in rows for s in json.loads(r["data"])["steps"]}
