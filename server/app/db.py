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


MIGRATIONS = [
    # Racky publishing: which note this guide became, its version when we last wrote it, uploaded images.
    "ALTER TABLE guides ADD COLUMN racky_note_id TEXT",
    "ALTER TABLE guides ADD COLUMN racky_version INTEGER",
    "ALTER TABLE guides ADD COLUMN racky_synced_at REAL",
    "ALTER TABLE guides ADD COLUMN racky_url TEXT",
    "ALTER TABLE guides ADD COLUMN racky_error TEXT",
    "ALTER TABLE guides ADD COLUMN racky_images TEXT NOT NULL DEFAULT '{}'",
    "ALTER TABLE guides ADD COLUMN racky_public_url TEXT",
    # Blurred areas on a step's screenshot, as fractions of the image: [{x, y, w, h}]
    "ALTER TABLE steps ADD COLUMN redactions TEXT NOT NULL DEFAULT '[]'",
    # Accounts: who made a guide, which library it is in, optional team tag. Guides made before accounts
    # existed (with the shared server key) go to the shared library.
    "ALTER TABLE guides ADD COLUMN owner_id TEXT",
    "ALTER TABLE guides ADD COLUMN library TEXT NOT NULL DEFAULT 'shared'",
    "ALTER TABLE guides ADD COLUMN team TEXT NOT NULL DEFAULT ''",
]


def init():
    SHOTS_DIR.mkdir(parents=True, exist_ok=True)
    with conn() as c:
        c.executescript(SCHEMA)
        c.execute("CREATE TABLE IF NOT EXISTS meta (key TEXT PRIMARY KEY, value TEXT)")
        row = c.execute("SELECT value FROM meta WHERE key='schema'").fetchone()
        done = int(row[0]) if row else 0
        for i, sql in enumerate(MIGRATIONS[done:], start=done):
            c.execute(sql)
        c.execute("INSERT OR REPLACE INTO meta VALUES ('schema', ?)", (str(len(MIGRATIONS)),))


def set_racky(guide_id: str, **fields):
    """Store Racky sync state without touching updated_at (so syncing doesn't trigger another sync)."""
    if not fields:
        return
    with conn() as c:
        c.execute(f"UPDATE guides SET {', '.join(f'racky_{k}=?' for k in fields)} WHERE id=?",
                  (*fields.values(), guide_id))


def guides_needing_sync(quiet_for: float) -> list[str]:
    """Published guides edited since their last sync, and not edited in the last `quiet_for` seconds."""
    with conn() as c:
        rows = c.execute("""SELECT id FROM guides WHERE racky_note_id IS NOT NULL
                            AND updated_at > COALESCE(racky_synced_at, 0) AND updated_at < ?""",
                         (time.time() - quiet_for,)).fetchall()
    return [r[0] for r in rows]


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
    d["redactions"] = json.loads(d.get("redactions") or "[]")
    d["highlight"] = bool(d["highlight"])
    d["has_shot"] = bool(d["has_shot"])
    return d


def _guide(row) -> dict:
    return dict(row)


def create_guide(title: str, start_url: str = "", owner_id: str | None = None, library: str = "private",
                 team: str = "") -> dict:
    now = time.time()
    g = dict(id=new_id(), share_id=secrets.token_urlsafe(9), title=title or "Untitled guide",
             description="", start_url=start_url, created_at=now, updated_at=now, owner_id=owner_id,
             library=library if library in ("private", "shared") else "private", team=team)
    with conn() as c:
        c.execute(f"INSERT INTO guides ({', '.join(g)}) VALUES ({', '.join(':' + k for k in g)})", g)
    return get_guide(g["id"], with_steps=False)


def list_guides(viewer_id: str | None = None, library: str | None = None, team: str | None = None,
                see_all: bool = False) -> list[dict]:
    """Guides a person can see: the shared library plus their own private guides."""
    where, args = [], []
    if not see_all:
        where.append("(g.library='shared' OR g.owner_id=?)")
        args.append(viewer_id)
    if library == "shared":
        where.append("g.library='shared'")
    elif library == "private":
        where.append("g.library='private' AND g.owner_id IS ?")
        args.append(viewer_id)
    if team:
        where.append("g.team=?")
        args.append(team)
    sql = f"""SELECT g.*, COUNT(s.id) AS step_count, u.display_name AS owner_name,
                     (SELECT id FROM steps WHERE guide_id=g.id AND has_shot=1 ORDER BY position LIMIT 1) AS cover_step
              FROM guides g LEFT JOIN steps s ON s.guide_id=g.id LEFT JOIN users u ON u.id=g.owner_id
              {'WHERE ' + ' AND '.join(where) if where else ''}
              GROUP BY g.id ORDER BY g.updated_at DESC"""
    with conn() as c:
        rows = c.execute(sql, args).fetchall()
    return [dict(r) for r in rows]


def teams() -> list[str]:
    with conn() as c:
        rows = c.execute("""SELECT team FROM users WHERE team<>'' UNION SELECT team FROM guides WHERE team<>''
                            ORDER BY 1""").fetchall()
    return [r[0] for r in rows]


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
    allowed = {k: v for k, v in fields.items() if k in ("title", "description", "library", "team", "owner_id")
               and v is not None}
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


def add_step(guide_id: str, s: dict, after: str | None = None) -> dict:
    """Append a step, or insert it right after the step `after`."""
    with conn() as c:
        pos = c.execute("SELECT COALESCE(MAX(position), 0) + 1 FROM steps WHERE guide_id=?", (guide_id,)).fetchone()[0]
        if after:
            row = c.execute("SELECT position FROM steps WHERE id=? AND guide_id=?", (after, guide_id)).fetchone()
            if row:
                nxt = c.execute("SELECT MIN(position) FROM steps WHERE guide_id=? AND position>?",
                                (guide_id, row[0])).fetchone()[0]
                pos = (row[0] + nxt) / 2 if nxt is not None else row[0] + 1
        row = dict(id=s.get("id") or new_id(), guide_id=guide_id, position=pos, kind=s["kind"], text=s["text"],
                   tip=s.get("tip", ""), highlight=int(s.get("highlight", True)),
                   target=json.dumps(s.get("target") or {}), click_x=s.get("click_x"), click_y=s.get("click_y"),
                   vw=s.get("vw"), vh=s.get("vh"), url=s.get("url", ""), page_title=s.get("page_title", ""),
                   has_shot=int(s.get("has_shot", False)), created_at=time.time())
        c.execute(f"INSERT INTO steps ({', '.join(row)}) VALUES ({', '.join(':' + k for k in row)})", row)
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
    if "redactions" in fields and fields["redactions"] is not None:
        cols["redactions"] = json.dumps(fields["redactions"])
    if fields.get("clear_click"):
        cols["click_x"] = cols["click_y"] = None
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
    for p in (shot_path(step_id), shot_path(step_id, True), SHOTS_DIR / f"{step_id}.r.jpg"):
        if p.exists():
            p.unlink()
