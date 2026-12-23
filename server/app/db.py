"""SQLite storage for guides and steps. Screenshots live on disk next to the DB."""
import json
import os
import secrets
import sqlite3
import time
import unicodedata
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
CREATE TABLE IF NOT EXISTS guide_views (
  guide_id TEXT NOT NULL REFERENCES guides(id) ON DELETE CASCADE,
  day TEXT NOT NULL,
  views INTEGER NOT NULL DEFAULT 0,
  PRIMARY KEY (guide_id, day)
);
CREATE TABLE IF NOT EXISTS guide_versions (
  id TEXT PRIMARY KEY,
  guide_id TEXT NOT NULL REFERENCES guides(id) ON DELETE CASCADE,
  created_at REAL NOT NULL,
  user_id TEXT,
  reason TEXT NOT NULL DEFAULT '',
  data TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS versions_guide ON guide_versions(guide_id, created_at);
CREATE TABLE IF NOT EXISTS comments (
  id TEXT PRIMARY KEY,
  guide_id TEXT NOT NULL REFERENCES guides(id) ON DELETE CASCADE,
  step_id TEXT,
  user_id TEXT,
  body TEXT NOT NULL,
  resolved INTEGER NOT NULL DEFAULT 0,
  created_at REAL NOT NULL
);
CREATE INDEX IF NOT EXISTS comments_guide ON comments(guide_id, created_at);
CREATE TABLE IF NOT EXISTS pages (
  id TEXT PRIMARY KEY,
  share_id TEXT UNIQUE NOT NULL,
  title TEXT NOT NULL,
  description TEXT NOT NULL DEFAULT '',
  owner_id TEXT,
  library TEXT NOT NULL DEFAULT 'private',
  items TEXT NOT NULL DEFAULT '[]',
  created_at REAL NOT NULL,
  updated_at REAL NOT NULL
);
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
    # Drawn on the screenshot: arrows, boxes and text labels, as fractions of the original image.
    "ALTER TABLE steps ADD COLUMN annotations TEXT NOT NULL DEFAULT '[]'",
    # Crop of the screenshot ({x, y, w, h} fractions of the original), or '' for none.
    "ALTER TABLE steps ADD COLUMN crop TEXT NOT NULL DEFAULT ''",
    # Folders are labels like "Onboarding" or "Onboarding/Accounts".
    "ALTER TABLE guides ADD COLUMN folder TEXT NOT NULL DEFAULT ''",
    # Translations are their own guides, linked to the guide they were translated from.
    "ALTER TABLE guides ADD COLUMN source_id TEXT",
    "ALTER TABLE guides ADD COLUMN language TEXT NOT NULL DEFAULT ''",
    "ALTER TABLE guides ADD COLUMN translated_at REAL",
    # Share links can be turned off (0) and replaced (a new share_id).
    "ALTER TABLE guides ADD COLUMN link_on INTEGER NOT NULL DEFAULT 1",
    "ALTER TABLE pages ADD COLUMN link_on INTEGER NOT NULL DEFAULT 1",
    # Trash: a deleted guide keeps everything until it is restored or removed for good.
    "ALTER TABLE guides ADD COLUMN deleted_at REAL",
    "ALTER TABLE guides ADD COLUMN deleted_by TEXT",
    # Who recorded a guide, once an admin has handed it to someone else.
    "ALTER TABLE guides ADD COLUMN recorded_by TEXT",
    # "Check this guide again" reminders: how often (days, 0 = never), when next, and who last checked it.
    "ALTER TABLE guides ADD COLUMN review_days INTEGER NOT NULL DEFAULT 0",
    "ALTER TABLE guides ADD COLUMN review_due REAL",
    "ALTER TABLE guides ADD COLUMN reviewed_at REAL",
    "ALTER TABLE guides ADD COLUMN reviewed_by TEXT",
    # Which picture a step shows: '' for the recorded one, a new id each time it is replaced (see history.py).
    "ALTER TABLE steps ADD COLUMN shot_id TEXT NOT NULL DEFAULT ''",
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
        rows = c.execute("""SELECT id FROM guides WHERE racky_note_id IS NOT NULL AND deleted_at IS NULL
                            AND updated_at > COALESCE(racky_synced_at, 0) AND updated_at < ?""",
                         (time.time() - quiet_for,)).fetchall()
    return [r[0] for r in rows]


def fold(s: str | None) -> str | None:
    """Text for comparing without case, in any language, however its accents are stored."""
    return unicodedata.normalize("NFC", unicodedata.normalize("NFC", s).casefold()) if s is not None else None


@contextmanager
def conn():
    c = sqlite3.connect(DB_PATH)
    c.row_factory = sqlite3.Row
    c.execute("PRAGMA foreign_keys = ON")
    # SQLite's own LOWER only knows A to Z, so "Über" and "Открыть" need Python's.
    c.create_function("FOLD", 1, fold, deterministic=True)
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
    d["annotations"] = json.loads(d.get("annotations") or "[]")
    d["crop"] = json.loads(d["crop"]) if d.get("crop") else None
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


def _like(q: str) -> str:
    return "%" + q.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_") + "%"


def list_guides(viewer_id: str | None = None, library: str | None = None, team: str | None = None,
                see_all: bool = False, q: str | None = None, folder: str | None = None,
                review_due: bool = False) -> list[dict]:
    """Guides a person can see: the shared library plus their own private guides.

    `q` searches titles, summaries, step text and tips; every word must appear somewhere in the guide."""
    where, args = ["g.deleted_at IS NULL"], []
    if review_due:
        where.append("g.review_due<=?")
        args.append(time.time())
    for word in (q or "").split()[:8]:
        pat = _like(fold(word))
        where.append(r"""(FOLD(g.title) LIKE ? ESCAPE '\' OR FOLD(g.description) LIKE ? ESCAPE '\'
                     OR EXISTS (SELECT 1 FROM steps x WHERE x.guide_id=g.id
                                AND (FOLD(x.text) LIKE ? ESCAPE '\' OR FOLD(x.tip) LIKE ? ESCAPE '\')))""")
        args += [pat] * 4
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
    if folder:  # a folder includes its subfolders
        where.append(r"(g.folder=? OR g.folder LIKE ? ESCAPE '\')")
        args += [folder, _like(folder + "/")[1:]]
    words = (q or "").split()
    match_col, match_args = "NULL", []
    if words:  # the first step that mentions the first word, shown under the title in results
        match_col = r"(SELECT text FROM steps x WHERE x.guide_id=g.id AND FOLD(x.text) LIKE ? ESCAPE '\' ORDER BY position LIMIT 1)"
        match_args = [_like(fold(words[0]))]
    args = match_args + args
    sql = f"""SELECT g.*, COUNT(s.id) AS step_count, u.display_name AS owner_name, {match_col} AS match_text,
                     (SELECT COALESCE(SUM(views), 0) FROM guide_views v WHERE v.guide_id=g.id) AS views,
                     (SELECT id FROM steps WHERE guide_id=g.id AND has_shot=1 ORDER BY position LIMIT 1) AS cover_step
              FROM guides g LEFT JOIN steps s ON s.guide_id=g.id LEFT JOIN users u ON u.id=g.owner_id
              WHERE {' AND '.join(where)}
              GROUP BY g.id ORDER BY g.updated_at DESC"""
    with conn() as c:
        rows = c.execute(sql, args).fetchall()
    return [dict(r) for r in rows]


def teams() -> list[str]:
    with conn() as c:
        rows = c.execute("""SELECT team FROM users WHERE team<>'' UNION
                            SELECT team FROM guides WHERE team<>'' AND deleted_at IS NULL
                            ORDER BY 1""").fetchall()
    return [r[0] for r in rows]


def get_guide(guide_id: str = None, share_id: str = None, with_steps=True, trashed=False) -> dict | None:
    """A guide, or None when it doesn't exist or is in the trash (`trashed=True` finds those too)."""
    with conn() as c:
        if share_id:
            row = c.execute("SELECT * FROM guides WHERE share_id=?", (share_id,)).fetchone()
        else:
            row = c.execute("SELECT * FROM guides WHERE id=?", (guide_id,)).fetchone()
        if not row or (row["deleted_at"] and not trashed):
            return None
        g = _guide(row)
        if with_steps:
            g["steps"] = [_step(r) for r in c.execute(
                "SELECT * FROM steps WHERE guide_id=? ORDER BY position", (g["id"],))]
    return g


def touch(c, guide_id):
    c.execute("UPDATE guides SET updated_at=? WHERE id=?", (time.time(), guide_id))


def update_guide(guide_id: str, fields: dict):
    allowed = {k: v for k, v in fields.items()
               if k in ("title", "description", "library", "team", "owner_id", "folder", "source_id", "language",
                        "translated_at") and v is not None}
    if not allowed:
        return
    with conn() as c:
        sets = ", ".join(f"{k}=?" for k in allowed)
        c.execute(f"UPDATE guides SET {sets} WHERE id=?", (*allowed.values(), guide_id))
        touch(c, guide_id)


# ---------- Share links (guides and pages) ----------

def set_link(table: str, item_id: str, on: bool | None = None, replace: bool = False):
    """Turn a share link on or off, or swap it for a new one. Doesn't touch updated_at: the content is the same."""
    assert table in ("guides", "pages")
    with conn() as c:
        if on is not None:
            c.execute(f"UPDATE {table} SET link_on=? WHERE id=?", (int(on), item_id))
        if replace:
            c.execute(f"UPDATE {table} SET share_id=?, link_on=1 WHERE id=?", (secrets.token_urlsafe(9), item_id))


# ---------- "Check this guide again" reminders ----------

def set_review(guide_id: str, days: int):
    """Remind every `days` days from now; 0 turns the reminder off."""
    with conn() as c:
        c.execute("UPDATE guides SET review_days=?, review_due=? WHERE id=?",
                  (days, time.time() + days * 86400 if days else None, guide_id))


def mark_reviewed(guide_id: str, user_id: str | None):
    now = time.time()
    with conn() as c:
        c.execute("""UPDATE guides SET reviewed_at=?, reviewed_by=?,
                     review_due=CASE WHEN review_days>0 THEN ? + review_days * 86400 END WHERE id=?""",
                  (now, user_id, now, guide_id))


# ---------- Trash ----------

def trash_guide(guide_id: str, user_id: str | None):
    with conn() as c:
        c.execute("UPDATE guides SET deleted_at=?, deleted_by=? WHERE id=?", (time.time(), user_id, guide_id))


def untrash_guide(guide_id: str):
    with conn() as c:
        c.execute("UPDATE guides SET deleted_at=NULL, deleted_by=NULL WHERE id=?", (guide_id,))


def list_trash(viewer_id: str | None, is_admin: bool = False, see_all: bool = False) -> list[dict]:
    """Trashed guides this person could delete for good: their own, plus shared ones for admins."""
    sql = """SELECT g.id, g.title, g.library, g.owner_id, g.deleted_at, u.display_name AS owner_name,
                    d.display_name AS deleted_by_name,
                    (SELECT COUNT(*) FROM steps s WHERE s.guide_id=g.id) AS step_count
             FROM guides g LEFT JOIN users u ON u.id=g.owner_id LEFT JOIN users d ON d.id=g.deleted_by
             WHERE g.deleted_at IS NOT NULL"""
    args = []
    if not see_all:
        sql += " AND (g.owner_id=? OR (? AND g.library='shared'))"
        args = [viewer_id, int(is_admin)]
    with conn() as c:
        return [dict(r) for r in c.execute(sql + " ORDER BY g.deleted_at DESC", args)]


def expired_trash(days: float) -> list[str]:
    with conn() as c:
        return [r[0] for r in c.execute("SELECT id FROM guides WHERE deleted_at<?", (time.time() - days * 86400,))]


# ---------- Handing one person's guides and pages to another ----------

def owned_counts(user_id: str) -> dict:
    with conn() as c:
        r = c.execute("""SELECT COALESCE(SUM(deleted_at IS NULL AND library='private'), 0) AS private,
                                COALESCE(SUM(deleted_at IS NULL AND library='shared'), 0) AS shared,
                                COALESCE(SUM(deleted_at IS NOT NULL), 0) AS trash
                         FROM guides WHERE owner_id=?""", (user_id,)).fetchone()
        pages = c.execute("SELECT COUNT(*) FROM pages WHERE owner_id=?", (user_id,)).fetchone()[0]
    return {**dict(r), "pages": pages}


def hand_over(from_id: str, to_id: str):
    with conn() as c:
        c.execute("UPDATE guides SET recorded_by=COALESCE(recorded_by, owner_id), owner_id=? WHERE owner_id=?",
                  (to_id, from_id))
        c.execute("UPDATE pages SET owner_id=? WHERE owner_id=?", (to_id, from_id))


def delete_guide(guide_id: str):
    """Remove a guide and its pictures for good. Deleting in the app goes to the trash first (trash_guide)."""
    g = get_guide(guide_id, trashed=True)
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
    for k in ("text", "tip", "kind", "url", "page_title", "shot_id", "click_x", "click_y", "vw", "vh"):
        if k in fields and fields[k] is not None:
            cols[k] = fields[k]
    for k in ("highlight", "has_shot"):
        if k in fields and fields[k] is not None:
            cols[k] = int(bool(fields[k]))
    if "target" in fields and fields["target"] is not None:
        cols["target"] = json.dumps(fields["target"])
    for k in ("redactions", "annotations"):
        if k in fields and fields[k] is not None:
            cols[k] = json.dumps(fields[k])
    if "crop" in fields:
        if fields["crop"] is not None:
            cols["crop"] = json.dumps(fields["crop"]) if fields["crop"] else ""
    if fields.get("clear_crop"):
        cols["crop"] = ""
    if fields.get("clear_click"):
        cols["click_x"] = cols["click_y"] = None
    if cols:
        with conn() as c:
            c.execute(f"UPDATE steps SET {', '.join(f'{k}=?' for k in cols)} WHERE id=?", (*cols.values(), step_id))
            row = c.execute("SELECT guide_id FROM steps WHERE id=?", (step_id,)).fetchone()
            if row:
                touch(c, row[0])
    return get_step(step_id)


def update_unless_edited(table: str, item_id: str, seen: dict, new: dict) -> bool:
    """Write `new` only if the row still holds what the caller read (`seen`). False when someone changed it since,
    or it is gone, so slow work such as AI polish never overwrites a person's edit."""
    assert table in ("guides", "steps")
    with conn() as c:
        done = c.execute(f"""UPDATE {table} SET {', '.join(f'{k}=?' for k in new)}
                             WHERE id=? AND {' AND '.join(f'{k}=?' for k in seen)}""",
                         (*new.values(), item_id, *seen.values())).rowcount == 1
        if done:
            touch(c, item_id if table == "guides" else
                  c.execute("SELECT guide_id FROM steps WHERE id=?", (item_id,)).fetchone()[0])
    return done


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


# ---------- Folders ----------

def folders(viewer_id: str | None, see_all: bool = False) -> list[str]:
    """Folder names in use on guides the person can see, with their parent folders."""
    sql = "SELECT DISTINCT folder FROM guides WHERE folder<>'' AND deleted_at IS NULL"
    args = []
    if not see_all:
        sql += " AND (library='shared' OR owner_id=?)"
        args.append(viewer_id)
    with conn() as c:
        names = [r[0] for r in c.execute(sql, args)]
    out = set()
    for n in names:
        parts = n.split("/")
        for i in range(1, len(parts) + 1):
            out.add("/".join(parts[:i]))
    return sorted(out, key=str.lower)


# ---------- Views ----------

def count_view(guide_id: str):
    day = time.strftime("%Y-%m-%d")
    with conn() as c:
        c.execute("""INSERT INTO guide_views (guide_id, day, views) VALUES (?, ?, 1)
                     ON CONFLICT(guide_id, day) DO UPDATE SET views=views+1""", (guide_id, day))


def view_stats(guide_id: str, days: int = 30) -> dict:
    since = time.strftime("%Y-%m-%d", time.localtime(time.time() - (days - 1) * 86400))
    with conn() as c:
        total = c.execute("SELECT COALESCE(SUM(views), 0) FROM guide_views WHERE guide_id=?", (guide_id,)).fetchone()[0]
        rows = dict(c.execute("SELECT day, views FROM guide_views WHERE guide_id=? AND day>=?", (guide_id, since)).fetchall())
    series = []
    for i in range(days - 1, -1, -1):
        d = time.strftime("%Y-%m-%d", time.localtime(time.time() - i * 86400))
        series.append({"day": d, "views": rows.get(d, 0)})
    return {"total": total, "last_30_days": sum(s["views"] for s in series), "days": series}


# ---------- Comments ----------

def list_comments(guide_id: str) -> list[dict]:
    with conn() as c:
        rows = c.execute("""SELECT k.*, u.display_name AS author FROM comments k LEFT JOIN users u ON u.id=k.user_id
                            WHERE k.guide_id=? ORDER BY k.created_at""", (guide_id,)).fetchall()
    return [{**dict(r), "resolved": bool(r["resolved"])} for r in rows]


def add_comment(guide_id: str, step_id: str | None, user_id: str | None, body: str) -> dict:
    cid = new_id()
    with conn() as c:
        c.execute("INSERT INTO comments (id, guide_id, step_id, user_id, body, created_at) VALUES (?,?,?,?,?,?)",
                  (cid, guide_id, step_id, user_id, body, time.time()))
    return get_comment(cid)


def get_comment(cid: str) -> dict | None:
    with conn() as c:
        r = c.execute("""SELECT k.*, u.display_name AS author FROM comments k LEFT JOIN users u ON u.id=k.user_id
                         WHERE k.id=?""", (cid,)).fetchone()
    return {**dict(r), "resolved": bool(r["resolved"])} if r else None


def set_comment(cid: str, resolved: bool):
    with conn() as c:
        c.execute("UPDATE comments SET resolved=? WHERE id=?", (int(resolved), cid))


def delete_comment(cid: str):
    with conn() as c:
        c.execute("DELETE FROM comments WHERE id=?", (cid,))


# ---------- Pages: several guides (plus headings and text) gathered into one document ----------

def _page(r) -> dict:
    d = dict(r)
    d["items"] = json.loads(d["items"] or "[]")
    return d


def create_page(title: str, owner_id: str | None, library: str = "private") -> dict:
    now = time.time()
    pid = new_id()
    with conn() as c:
        c.execute("""INSERT INTO pages (id, share_id, title, owner_id, library, created_at, updated_at)
                     VALUES (?,?,?,?,?,?,?)""", (pid, secrets.token_urlsafe(9), title or "Untitled page", owner_id,
                                                  library if library in ("private", "shared") else "private", now, now))
    return get_page(pid)


def get_page(page_id: str = None, share_id: str = None) -> dict | None:
    with conn() as c:
        r = (c.execute("SELECT * FROM pages WHERE share_id=?", (share_id,)) if share_id
             else c.execute("SELECT * FROM pages WHERE id=?", (page_id,))).fetchone()
    return _page(r) if r else None


def list_pages(viewer_id: str | None, see_all: bool = False) -> list[dict]:
    sql = """SELECT p.*, u.display_name AS owner_name FROM pages p LEFT JOIN users u ON u.id=p.owner_id"""
    args = []
    if not see_all:
        sql += " WHERE p.library='shared' OR p.owner_id=?"
        args.append(viewer_id)
    with conn() as c:
        return [_page(r) for r in c.execute(sql + " ORDER BY p.updated_at DESC", args)]


def update_page(page_id: str, fields: dict):
    cols = {k: v for k, v in fields.items() if k in ("title", "description", "library") and v is not None}
    if fields.get("items") is not None:
        cols["items"] = json.dumps(fields["items"])
    if not cols:
        return
    cols["updated_at"] = time.time()
    with conn() as c:
        c.execute(f"UPDATE pages SET {', '.join(f'{k}=?' for k in cols)} WHERE id=?", (*cols.values(), page_id))


def delete_page(page_id: str):
    with conn() as c:
        c.execute("DELETE FROM pages WHERE id=?", (page_id,))
