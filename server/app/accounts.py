"""User accounts, sign-in tokens and invites.

- Passwords: scrypt (stdlib), never stored or logged in plain text.
- Sign-in gives each device its own token (web, Windows app, extension); only a SHA-256 of it is stored, so a
  leaked database doesn't leak working tokens. People can see and revoke their devices.
- Admins invite people with a one-time link (7 days) where they choose their own password.
- TRAILMARK_TOKEN stays as a server key for first-time setup and automation: it acts as an admin that is not a
  person, and should not be handed out.
"""
import hashlib
import hmac
import re
import secrets
import time

from . import db

INVITE_DAYS = 7
USERNAME = re.compile(r"^[a-z0-9][a-z0-9._-]{1,39}$")

SCHEMA = """
CREATE TABLE IF NOT EXISTS users (
  id TEXT PRIMARY KEY,
  username TEXT UNIQUE NOT NULL,
  display_name TEXT NOT NULL DEFAULT '',
  team TEXT NOT NULL DEFAULT '',
  password_hash TEXT,
  is_admin INTEGER NOT NULL DEFAULT 0,
  disabled INTEGER NOT NULL DEFAULT 0,
  invite_hash TEXT,
  invite_expires REAL,
  created_at REAL NOT NULL
);
CREATE TABLE IF NOT EXISTS tokens (
  id TEXT PRIMARY KEY,
  user_id TEXT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
  name TEXT NOT NULL,
  token_hash TEXT UNIQUE NOT NULL,
  created_at REAL NOT NULL,
  last_used_at REAL
);
"""

SYSTEM = {"id": None, "username": "server-key", "display_name": "Server key", "team": "", "is_admin": True,
          "system": True}


class AccountError(Exception):
    def __init__(self, msg, status=400):
        super().__init__(msg)
        self.status = status


def init():
    with db.conn() as c:
        c.executescript(SCHEMA)


# ---------------- passwords and tokens ----------------

def hash_password(pw: str) -> str:
    salt = secrets.token_bytes(16)
    h = hashlib.scrypt(pw.encode(), salt=salt, n=2 ** 14, r=8, p=1, dklen=32)
    return f"scrypt${salt.hex()}${h.hex()}"


def check_password(pw: str, stored: str | None) -> bool:
    if not stored or not stored.startswith("scrypt$"):
        return False
    _, salt, h = stored.split("$")
    got = hashlib.scrypt(pw.encode(), salt=bytes.fromhex(salt), n=2 ** 14, r=8, p=1, dklen=32)
    return hmac.compare_digest(got.hex(), h)


def _sha(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def validate_password(pw: str):
    if len(pw or "") < 10:
        raise AccountError("Use at least 10 characters for the password.")


def public(u: dict | None) -> dict | None:
    if not u:
        return None
    return {"id": u["id"], "username": u["username"], "display_name": u.get("display_name") or u["username"],
            "team": u.get("team", ""), "is_admin": bool(u.get("is_admin")), "disabled": bool(u.get("disabled")),
            "has_password": bool(u.get("password_hash")), "system": bool(u.get("system")),
            "invite_pending": bool(u.get("invite_hash")) and not u.get("password_hash")}


# ---------------- users ----------------

def count_users() -> int:
    with db.conn() as c:
        return c.execute("SELECT COUNT(*) FROM users").fetchone()[0]


def get_user(user_id: str) -> dict | None:
    with db.conn() as c:
        r = c.execute("SELECT * FROM users WHERE id=?", (user_id,)).fetchone()
    return dict(r) if r else None


def by_username(username: str) -> dict | None:
    with db.conn() as c:
        r = c.execute("SELECT * FROM users WHERE username=?", ((username or "").strip().lower(),)).fetchone()
    return dict(r) if r else None


def list_users() -> list[dict]:
    with db.conn() as c:
        rows = c.execute("SELECT * FROM users ORDER BY is_admin DESC, username").fetchall()
    return [public(dict(r)) for r in rows]


def create_user(username: str, display_name: str = "", team: str = "", is_admin: bool = False,
                password: str | None = None) -> tuple[dict, str | None]:
    """Returns (user, invite_token). With a password the account is ready; without, an invite is made."""
    username = (username or "").strip().lower()
    if not USERNAME.match(username):
        raise AccountError("Usernames are 2 to 40 characters: letters, numbers, dot, dash or underscore.")
    if by_username(username):
        raise AccountError("That username is taken.", 409)
    invite = None
    u = {"id": db.new_id(), "username": username, "display_name": display_name.strip() or username,
         "team": team.strip(), "password_hash": None, "is_admin": int(is_admin), "disabled": 0,
         "invite_hash": None, "invite_expires": None, "created_at": time.time()}
    if password:
        validate_password(password)
        u["password_hash"] = hash_password(password)
    else:
        invite = secrets.token_urlsafe(24)
        u["invite_hash"], u["invite_expires"] = _sha(invite), time.time() + INVITE_DAYS * 86400
    with db.conn() as c:
        c.execute(f"INSERT INTO users ({', '.join(u)}) VALUES ({', '.join(':' + k for k in u)})", u)
    return public(u), invite


def update_user(user_id: str, fields: dict) -> dict:
    allowed = {}
    for k in ("display_name", "team"):
        if fields.get(k) is not None:
            allowed[k] = str(fields[k]).strip()
    for k in ("is_admin", "disabled"):
        if fields.get(k) is not None:
            allowed[k] = int(bool(fields[k]))
    if allowed:
        with db.conn() as c:
            c.execute(f"UPDATE users SET {', '.join(f'{k}=?' for k in allowed)} WHERE id=?", (*allowed.values(), user_id))
            if allowed.get("disabled"):
                c.execute("DELETE FROM tokens WHERE user_id=?", (user_id,))  # signs them out everywhere
                c.execute("DELETE FROM api_keys WHERE user_id=?", (user_id,))
    return public(get_user(user_id))


def new_invite(user_id: str) -> str:
    """A fresh invite / password-reset link. Signs the person out everywhere and removes their API keys."""
    invite = secrets.token_urlsafe(24)
    with db.conn() as c:
        c.execute("UPDATE users SET invite_hash=?, invite_expires=? WHERE id=?",
                  (_sha(invite), time.time() + INVITE_DAYS * 86400, user_id))
        c.execute("DELETE FROM tokens WHERE user_id=?", (user_id,))
        c.execute("DELETE FROM api_keys WHERE user_id=?", (user_id,))
    return invite


def invite_user(invite: str) -> dict | None:
    with db.conn() as c:
        r = c.execute("SELECT * FROM users WHERE invite_hash=?", (_sha(invite or ""),)).fetchone()
    if not r or (r["invite_expires"] or 0) < time.time() or r["disabled"]:
        return None
    return dict(r)


def accept_invite(invite: str, password: str) -> dict:
    u = invite_user(invite)
    if not u:
        raise AccountError("This link has expired or was already used. Ask an admin for a new one.", 410)
    validate_password(password)
    with db.conn() as c:
        c.execute("UPDATE users SET password_hash=?, invite_hash=NULL, invite_expires=NULL WHERE id=?",
                  (hash_password(password), u["id"]))
    return get_user(u["id"])


def change_password(user_id: str, current: str, new: str, keep_token: str = "") -> int:
    """Signs out every other device, in case someone else had the old password. Returns how many."""
    u = get_user(user_id)
    if not check_password(current, u["password_hash"]):
        raise AccountError("The current password is wrong.", 403)
    validate_password(new)
    with db.conn() as c:
        c.execute("UPDATE users SET password_hash=? WHERE id=?", (hash_password(new), user_id))
        return c.execute("DELETE FROM tokens WHERE user_id=? AND token_hash<>?", (user_id, _sha(keep_token))).rowcount


# ---------------- sign-in ----------------

_failures: dict[str, list[float]] = {}


def login(username: str, password: str, device: str) -> tuple[dict, str]:
    key = (username or "").strip().lower()
    recent = [t for t in _failures.get(key, []) if t > time.time() - 300]
    if len(recent) >= 8:
        raise AccountError("Too many wrong passwords. Wait 5 minutes and try again.", 429)
    u = by_username(key)
    ok = check_password(password or "", u["password_hash"] if u else None)
    if not u:
        check_password(password or "", hash_password("timing"))  # same work for unknown names
    if not ok or u["disabled"]:
        _failures[key] = recent + [time.time()]
        raise AccountError("Wrong username or password.", 401)
    _failures.pop(key, None)
    return public(u), issue_token(u["id"], device)


def issue_token(user_id: str, name: str) -> str:
    token = "tm_" + secrets.token_urlsafe(32)
    with db.conn() as c:
        c.execute("INSERT INTO tokens (id, user_id, name, token_hash, created_at) VALUES (?,?,?,?,?)",
                  (db.new_id(), user_id, (name or "Device").strip()[:80], _sha(token), time.time()))
    return token


def user_for_token(token: str) -> dict | None:
    if not token:
        return None
    with db.conn() as c:
        r = c.execute("""SELECT u.*, t.id AS token_id, t.last_used_at FROM tokens t JOIN users u ON u.id=t.user_id
                         WHERE t.token_hash=?""", (_sha(token),)).fetchone()
        if not r or r["disabled"]:
            return None
        if (r["last_used_at"] or 0) < time.time() - 60:
            c.execute("UPDATE tokens SET last_used_at=? WHERE id=?", (time.time(), r["token_id"]))
    return dict(r)


def list_tokens(user_id: str) -> list[dict]:
    with db.conn() as c:
        rows = c.execute("SELECT id, name, created_at, last_used_at FROM tokens WHERE user_id=? ORDER BY created_at DESC",
                         (user_id,)).fetchall()
    return [dict(r) for r in rows]


def revoke_token(user_id: str, token_id: str):
    with db.conn() as c:
        c.execute("DELETE FROM tokens WHERE id=? AND user_id=?", (token_id, user_id))


def logout(token: str):
    with db.conn() as c:
        c.execute("DELETE FROM tokens WHERE token_hash=?", (_sha(token),))
