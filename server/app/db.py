"""SQLite storage for guides and steps. Screenshots live on disk next to the DB."""
import json
import os
import secrets
import sqlite3
import time
import uuid
from contextlib import contextmanager
from pathlib import Path

DATA_DIR = Path(os.environ.get("TRAILMARK_DATA", "/data"))
SHOTS_DIR = DATA_DIR / "shots"
DB_PATH = DATA_DIR / "trailmark.db"

SCHEMA = """
CREATE TABLE IF NOT EXISTS guides (
  id TEXT PRIMARY KEY,
  share_id TEXT UNIQUE NOT NULL,
  title TEXT NOT NULL,
  description TEXT NOT NULL DEFAULT '',
  start_url TEXT NOT NULL DEFAULT '',
  created_at REAL NOT NULL,
  updated_at REAL NOT NULL
);
CREATE TABLE IF NOT EXISTS steps (
  id TEXT PRIMARY KEY,
  guide_id TEXT NOT NULL REFERENCES guides(id) ON DELETE CASCADE,
  position REAL NOT NULL,
  kind TEXT NOT NULL,
  text TEXT NOT NULL,
  tip TEXT NOT NULL DEFAULT '',
  highlight INTEGER NOT NULL DEFAULT 1,
  target TEXT NOT NULL DEFAULT '{}',
  click_x REAL, click_y REAL,
  vw REAL, vh REAL,
  url TEXT NOT NULL DEFAULT '',
  page_title TEXT NOT NULL DEFAULT '',
  has_shot INTEGER NOT NULL DEFAULT 0,
  created_at REAL NOT NULL
);
CREATE INDEX IF NOT EXISTS steps_guide ON steps(guide_id, position);
"""


def init():
    SHOTS_DIR.mkdir(parents=True, exist_ok=True)
    with conn() as c:
        c.executescript(SCHEMA)


@contextmanager
def conn():
    c = sqlite3.connect(DB_PATH)
    c.row_factory = sqlite3.Row
    c.execute("PRAGMA foreign_keys = ON")
    try:
        yield c
        c.commit()
    finally:
        c.close()


def new_id() -> str:
    return uuid.uuid4().hex


def shot_path(step_id: str, annotated: bool = False) -> Path:
    return SHOTS_DIR / f"{step_id}{'.a' if annotated else ''}.jpg"


def _step(row) -> dict:
    d = dict(row)
    d["target"] = json.loads(d["target"] or "{}")
    d["highlight"] = bool(d["highlight"])
    d["has_shot"] = bool(d["has_shot"])
    return d


def _guide(row) -> dict:
    return dict(row)


def create_guide(title: str, start_url: str = "") -> dict:
    now = time.time()
    g = dict(id=new_id(), share_id=secrets.token_urlsafe(9), title=title or "Untitled guide",
             description="", start_url=start_url, created_at=now, updated_at=now)
    with conn() as c:
        c.execute("INSERT INTO guides VALUES (:id,:share_id,:title,:description,:start_url,:created_at,:updated_at)", g)
    return g


def list_guides() -> list[dict]:
    with conn() as c:
        rows = c.execute(
            """SELECT g.*, COUNT(s.id) AS step_count,
                      (SELECT id FROM steps WHERE guide_id=g.id AND has_shot=1 ORDER BY position LIMIT 1) AS cover_step
               FROM guides g LEFT JOIN steps s ON s.guide_id=g.id
               GROUP BY g.id ORDER BY g.updated_at DESC"""
        ).fetchall()
    return [dict(r) for r in rows]


def get_guide(guide_id: str = None, share_id: str = None, with_steps=True) -> dict | None:
    with conn() as c:
        if share_id:
            row = c.execute("SELECT * FROM guides WHERE share_id=?", (share_id,)).fetchone()
        else:
            row = c.execute("SELECT * FROM guides WHERE id=?", (guide_id,)).fetchone()
        if not row:
            return None
        g = _guide(row)
        if with_steps:
            g["steps"] = [_step(r) for r in c.execute(
                "SELECT * FROM steps WHERE guide_id=? ORDER BY position", (g["id"],))]
    return g


def touch(c, guide_id):
    c.execute("UPDATE guides SET updated_at=? WHERE id=?", (time.time(), guide_id))


def update_guide(guide_id: str, fields: dict):
    allowed = {k: v for k, v in fields.items() if k in ("title", "description") and v is not None}
    if not allowed:
        return
    with conn() as c:
        sets = ", ".join(f"{k}=?" for k in allowed)
        c.execute(f"UPDATE guides SET {sets} WHERE id=?", (*allowed.values(), guide_id))
        touch(c, guide_id)


def delete_guide(guide_id: str):
    g = get_guide(guide_id)
    if not g:
        return
    for s in g["steps"]:
        _remove_shots(s["id"])
    with conn() as c:
        c.execute("DELETE FROM guides WHERE id=?", (guide_id,))


def last_step(guide_id: str) -> dict | None:
    with conn() as c:
        row = c.execute("SELECT * FROM steps WHERE guide_id=? ORDER BY position DESC LIMIT 1", (guide_id,)).fetchone()
    return _step(row) if row else None


def get_step(step_id: str) -> dict | None:
    with conn() as c:
        row = c.execute("SELECT * FROM steps WHERE id=?", (step_id,)).fetchone()
    return _step(row) if row else None


def add_step(guide_id: str, s: dict) -> dict:
    with conn() as c:
        pos = c.execute("SELECT COALESCE(MAX(position), 0) + 1 FROM steps WHERE guide_id=?", (guide_id,)).fetchone()[0]
        row = dict(id=s.get("id") or new_id(), guide_id=guide_id, position=pos, kind=s["kind"], text=s["text"],
                   tip=s.get("tip", ""), highlight=int(s.get("highlight", True)),
                   target=json.dumps(s.get("target") or {}), click_x=s.get("click_x"), click_y=s.get("click_y"),
                   vw=s.get("vw"), vh=s.get("vh"), url=s.get("url", ""), page_title=s.get("page_title", ""),
                   has_shot=int(s.get("has_shot", False)), created_at=time.time())
        c.execute("""INSERT INTO steps VALUES (:id,:guide_id,:position,:kind,:text,:tip,:highlight,:target,
                     :click_x,:click_y,:vw,:vh,:url,:page_title,:has_shot,:created_at)""", row)
        touch(c, guide_id)
    return get_step(row["id"])


def update_step(step_id: str, fields: dict) -> dict | None:
    cols = {}
    for k in ("text", "tip", "kind", "url", "page_title", "click_x", "click_y", "vw", "vh"):
        if k in fields and fields[k] is not None:
            cols[k] = fields[k]
    for k in ("highlight", "has_shot"):
        if k in fields and fields[k] is not None:
            cols[k] = int(bool(fields[k]))
    if "target" in fields and fields["target"] is not None:
        cols["target"] = json.dumps(fields["target"])
    if cols:
        with conn() as c:
            c.execute(f"UPDATE steps SET {', '.join(f'{k}=?' for k in cols)} WHERE id=?", (*cols.values(), step_id))
            row = c.execute("SELECT guide_id FROM steps WHERE id=?", (step_id,)).fetchone()
            if row:
                touch(c, row[0])
    return get_step(step_id)


def delete_step(step_id: str):
    _remove_shots(step_id)
    with conn() as c:
        row = c.execute("SELECT guide_id FROM steps WHERE id=?", (step_id,)).fetchone()
        c.execute("DELETE FROM steps WHERE id=?", (step_id,))
        if row:
            touch(c, row[0])


def reorder(guide_id: str, step_ids: list[str]):
    with conn() as c:
        for i, sid in enumerate(step_ids):
            c.execute("UPDATE steps SET position=? WHERE id=? AND guide_id=?", (i + 1, sid, guide_id))
        touch(c, guide_id)


def _remove_shots(step_id: str):
    for a in (False, True):
        p = shot_path(step_id, a)
        if p.exists():
            p.unlink()
