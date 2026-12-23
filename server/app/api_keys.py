"""Personal API keys for scripts and AI assistants.

A key acts as the person who made it, with less access. It never has admin rights, and it can't manage accounts,
devices or other keys. Only a SHA-256 of the key is stored. Each key has one access level:

- read:  look at the guides the person can see.
- draft: read, plus make guides in the person's own private library and edit those.
- write: read, plus change guides the way the person can in the editor.

`check` decides this in one place for every /api call. For read and draft it lists what is allowed, so a new
endpoint is closed to them until someone opens it on purpose.
"""
import re
import secrets
import time

from . import accounts, db

PREFIX = "tmk_"
ACCESS = ("read", "draft", "write")

SCHEMA = """
CREATE TABLE IF NOT EXISTS api_keys (
  id TEXT PRIMARY KEY,
  user_id TEXT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
  name TEXT NOT NULL,
  access TEXT NOT NULL,
  hint TEXT NOT NULL,
  key_hash TEXT UNIQUE NOT NULL,
  created_at REAL NOT NULL,
  expires_at REAL,
  last_used_at REAL
);
"""

# What a draft key may call besides GET. The guide or step has to be in the person's own private library.
_DRAFT_GUIDE = re.compile(r"^(PATCH /api/guides/\w+|POST /api/guides/\w+/steps(?:/manual)?|PUT /api/guides/\w+/(?:order|bulk))$")
_DRAFT_STEP = re.compile(r"^((PATCH|DELETE) /api/steps/\w+|PUT /api/steps/\w+/screenshot)$")
# Closed to every key, whatever its access: accounts, and removing a guide for good (deleting moves it to the trash).
_PERSON_ONLY = re.compile(r"^/api/(admin|auth|keys|me/)")


def init():
    with db.conn() as c:
        c.executescript(SCHEMA)


def _public(r) -> dict:
    return {**{k: r[k] for k in ("id", "name", "access", "hint", "created_at", "expires_at", "last_used_at")},
            "expired": bool(r["expires_at"]) and r["expires_at"] < time.time()}


def create(user_id: str, name: str, access: str, expires_in_days: int | None) -> tuple[dict, str]:
    """Returns (key info, the key itself). The key can't be shown again."""
    key = PREFIX + secrets.token_urlsafe(32)
    now = time.time()
    row = {"id": db.new_id(), "user_id": user_id, "name": name.strip()[:80] or "API key", "access": access,
           "hint": key[-4:], "key_hash": accounts._sha(key), "created_at": now,
           "expires_at": now + expires_in_days * 86400 if expires_in_days else None, "last_used_at": None}
    with db.conn() as c:
        c.execute(f"INSERT INTO api_keys ({', '.join(row)}) VALUES ({', '.join(':' + k for k in row)})", row)
    return _public(row), key


def list_keys(user_id: str) -> list[dict]:
    with db.conn() as c:
        rows = c.execute("SELECT * FROM api_keys WHERE user_id=? ORDER BY created_at DESC", (user_id,)).fetchall()
    return [_public(r) for r in rows]


def revoke(user_id: str, key_id: str):
    with db.conn() as c:
        c.execute("DELETE FROM api_keys WHERE id=? AND user_id=?", (key_id, user_id))


def user_for_key(key: str) -> dict | None:
    """The person a key belongs to, without admin rights and with the key's access under "key_access"."""
    if not key.startswith(PREFIX):
        return None
    with db.conn() as c:
        r = c.execute("""SELECT u.*, k.id AS key_id, k.access AS key_access, k.expires_at, k.last_used_at
                         FROM api_keys k JOIN users u ON u.id=k.user_id WHERE k.key_hash=?""",
                      (accounts._sha(key),)).fetchone()
        if not r or r["disabled"] or (r["expires_at"] and r["expires_at"] < time.time()):
            return None
        if (r["last_used_at"] or 0) < time.time() - 60:
            c.execute("UPDATE api_keys SET last_used_at=? WHERE id=?", (time.time(), r["key_id"]))
    return {**dict(r), "is_admin": 0}


def check(me: dict, method: str, path: str) -> str | None:
    """Why this key may not make this call, or None if it may."""
    access = me["key_access"]
    if _PERSON_ONLY.match(path):
        return "API keys can't manage accounts, devices or keys. Sign in to do that."
    if method == "DELETE" and path.startswith("/api/trash/"):
        return "API keys can't delete a guide for good. Sign in to do that."
    if method in ("GET", "HEAD") or access == "write":
        return None
    if access == "read":
        return "This API key is read-only."
    call = f"{method} {path}"
    if call == "POST /api/guides":
        return None  # create_guide refuses the shared library for draft keys
    target = path.split("/")[3] if path.count("/") >= 3 else ""
    if _DRAFT_STEP.match(call):
        target = (db.get_step(target) or {}).get("guide_id")
    elif not _DRAFT_GUIDE.match(call):
        return "This API key can only read guides and write drafts."
    g = db.get_guide(target, with_steps=False)
    # Missing guides and other people's private ones pass here, and the endpoint answers 404 for both.
    if g and g["library"] == "shared":
        return "This API key can only change your own private guides."
    return None
