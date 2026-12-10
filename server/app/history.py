"""Version history for guides: snapshots of the text, order, blur boxes, drawings and crops of every step.

A snapshot is taken before a change when the last one is more than CHECKPOINT_EVERY seconds old, and always
before big changes (AI polish, translation, restoring). Restoring brings back deleted steps with their
pictures: deleting a step moves its screenshots to shots/trash/ instead of removing them.
"""
import json
import shutil
import time

from . import db, images

CHECKPOINT_EVERY = 600
KEEP = 200
STEP_COLS = ("id", "position", "kind", "text", "tip", "highlight", "target", "click_x", "click_y", "vw", "vh", "url",
             "page_title", "has_shot", "created_at", "redactions", "annotations", "crop")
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


def purge_trash(step_ids):
    for sid in step_ids:
        for suf in SUFFIXES:
            p = trash_dir() / f"{sid}{suf}"
            if p.exists():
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


def restore(guide_id: str, version_id: str, user_id: str | None) -> bool:
    with db.conn() as c:
        row = c.execute("SELECT data FROM guide_versions WHERE id=? AND guide_id=?", (version_id, guide_id)).fetchone()
    if not row:
        return False
    snap = json.loads(row["data"])
    checkpoint(guide_id, user_id, "Before restoring an older version", force=True)
    keep = {s["id"] for s in snap["steps"]}
    with db.conn() as c:
        current = {r[0] for r in c.execute("SELECT id FROM steps WHERE guide_id=?", (guide_id,))}
    for sid in current - keep:
        trash_shots(sid)
    with db.conn() as c:
        c.execute(f"DELETE FROM steps WHERE guide_id=? AND id NOT IN ({','.join('?' * len(keep)) or 'NULL'})",
                  (guide_id, *keep))
        for s in snap["steps"]:
            if s["id"] not in current:
                s = {**s, "has_shot": int(bool(s["has_shot"]) and untrash_shots(s["id"]))}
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


def step_ids_ever(guide_id: str) -> set[str]:
    """Every step id in any snapshot (to clean up the trash when a guide is deleted)."""
    with db.conn() as c:
        rows = c.execute("SELECT data FROM guide_versions WHERE guide_id=?", (guide_id,)).fetchall()
    return {s["id"] for r in rows for s in json.loads(r["data"])["steps"]}
