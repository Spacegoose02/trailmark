"""Trailmark server: stores recorded guides, serves the editor and shareable guide pages."""
import asyncio
import base64
import hashlib
import hmac
import io
import json
import os
import re
import secrets
import time
import uuid
import zipfile
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Literal

from fastapi import Depends, FastAPI, File, Form, Header, HTTPException, Request, Security, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, HTMLResponse, PlainTextResponse, RedirectResponse, Response
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from . import accounts, ai, api_keys, db, history, images, mcp_server, privacy, racky, schemas, sharing
from .describe import describe
from .docx_export import render_docx
from .render import GUIDE_ME, render_guide, render_markdown, render_page
from .schemas import returns

TOKEN = os.environ.get("TRAILMARK_TOKEN", "").strip()
PUBLIC_URL = os.environ.get("TRAILMARK_PUBLIC_URL", "").rstrip("/")
TRASH_DAYS = float(os.environ.get("TRAILMARK_TRASH_DAYS", "").strip() or 30)  # then deleted guides go for good
MERGE_WINDOW = 180  # seconds: typing into a field you just clicked becomes one step
STATIC = Path(__file__).parent / "static"

@asynccontextmanager
async def lifespan(_app):
    _startup()
    tasks = [asyncio.create_task(_empty_trash_loop())]
    if racky.enabled():
        tasks.append(asyncio.create_task(racky.sync_loop(PUBLIC_URL)))
    async with mcp_endpoint.running():
        yield
    for t in tasks:
        t.cancel()


API_INTRO = """Record a task once and get a step-by-step how-to guide with screenshots.

**Signing in.** Send `Authorization: Bearer <key>` with every call. For scripts and AI tools, make an API key on your
account page (`tmk_...`) and give it the least access it needs: `read`, `draft` (read, and write private guides of
your own) or `write`. `POST /api/auth/login` returns a full-access token (`tm_...`) for recorders.

**Common calls.** Search with `GET /api/guides?q=...`, read one with `GET /api/guides/{guide_id}` or its
`markdown_url`, and create a whole guide with `POST /api/guides` and `steps`.

AI assistants can connect to `/mcp` (Model Context Protocol, Streamable HTTP) with the same API key."""

app = FastAPI(title="Trailmark", description=API_INTRO, docs_url="/api/docs", openapi_url="/api/openapi.json",
              lifespan=lifespan)
# Recorders (extension, Windows app) call the API from other origins; auth is by bearer token.
app.add_middleware(CORSMiddleware, allow_origins=["*"], allow_methods=["*"], allow_headers=["*"])


def _startup():
    global TOKEN
    db.init()
    accounts.init()
    api_keys.init()
    if not TOKEN:
        # No server key configured: create one on first start and keep it in the data folder.
        f = db.DATA_DIR / "token.txt"
        if not f.exists():
            f.write_text(secrets.token_urlsafe(24))
        TOKEN = f.read_text().strip()
    if accounts.count_users() == 0:
        print(f"Trailmark first-time setup: open /app/ and use this setup key to create the first admin: {TOKEN}",
              flush=True)


bearer = HTTPBearer(auto_error=False, scheme_name="Bearer",
                    description="An API key from your account page (`tmk_...`) or a sign-in token (`tm_...`).")


def auth(request: Request, creds: HTTPAuthorizationCredentials | None = Security(bearer)) -> dict:
    """The signed-in person (device token or API key), or the server key acting as a non-person admin."""
    got = creds.credentials.strip() if creds else ""
    if got and TOKEN and secrets.compare_digest(got.encode(), TOKEN.encode()):
        return dict(accounts.SYSTEM)
    if got.startswith(api_keys.PREFIX):
        u = api_keys.user_for_key(got)
        if not u:
            raise HTTPException(401, "This API key is wrong, expired or revoked.")
        refused = api_keys.check(u, request.method, request.scope["path"])  # the path the router matched
        if refused:
            raise HTTPException(403, refused)
        return u
    u = accounts.user_for_token(got)
    if not u:
        raise HTTPException(401, "Please sign in again.")
    return u


def admin(me: dict = Depends(auth)) -> dict:
    if not me.get("is_admin"):
        raise HTTPException(403, "Only admins can do that.")
    return me


def can_view(g: dict, me: dict) -> bool:
    return g["library"] == "shared" or g["owner_id"] == me["id"] or bool(me.get("system"))


def can_delete(g: dict, me: dict) -> bool:
    if me.get("system") or g["owner_id"] == me["id"]:
        return True
    return g["library"] == "shared" and bool(me.get("is_admin"))


def share_url(g: dict) -> str:
    return f"{PUBLIC_URL}/g/{g['share_id']}"


# Pictures and downloads for signed-in people. An <img> or a download can't send the bearer token, so the address
# carries a signature that lasts one to two days. The share link isn't used: it may be turned off or replaced.
SIG_PERIOD = 86400


def _sig(what: str, item_id: str, period: int | None = None) -> str:
    period = int(time.time() // SIG_PERIOD) if period is None else period
    return hmac.new(TOKEN.encode(), f"{what}:{item_id}:{period}".encode(), hashlib.sha256).hexdigest()[:32]


def _check_sig(what: str, item_id: str, k: str):
    now = int(time.time() // SIG_PERIOD)
    if not any(hmac.compare_digest(k.encode(), _sig(what, item_id, p).encode()) for p in (now, now - 1)):
        raise HTTPException(403, "This address has expired. Reload the guide in Trailmark.")


def step_image_url(step_id: str, v: int | None = None) -> str:
    return f"/api/img/{step_id}.jpg?k={_sig('img', step_id)}" + (f"&v={v}" if v else "")


@app.get("/api/img/{step_id}.jpg")
def signed_img(step_id: str, k: str = ""):
    """A step's picture for the editor. Addresses come from `image_url` and `cover_url`, and stop working in a day or two."""
    _check_sig("img", step_id, k)
    step = db.get_step(step_id)
    f = images.served_file(step) if step and db.get_guide(step["guide_id"], with_steps=False) else None
    if not f:
        raise HTTPException(404)
    return FileResponse(f, media_type="image/jpeg", headers={"Cache-Control": "private, no-cache"})


def markdown_url(g: dict) -> str:
    return f"{share_url(g)}/guide.md"


def site_url(request: Request) -> str:
    """This server's address, for links that have to work outside the browser."""
    return PUBLIC_URL or str(request.base_url).rstrip("/")


def with_urls(g: dict, me: dict | None = None) -> dict:
    g = dict(g)
    g["share_url"] = share_url(g)
    g["markdown_url"] = markdown_url(g)
    g["racky"] = racky.state(g["id"]) if g.get("racky_note_id") or g.get("racky_error") else None
    for k in [k for k in g if k.startswith("racky_") or k in ("deleted_at", "deleted_by")]:
        g.pop(k)
    g["link_on"] = bool(g["link_on"])
    owner = accounts.get_user(g["owner_id"]) if g.get("owner_id") else None
    g["owner"] = {"id": owner["id"], "display_name": owner["display_name"]} if owner else None
    recorder = accounts.get_user(g["recorded_by"]) if g.get("recorded_by") else None
    g["recorded_by"] = recorder["display_name"] if recorder else None
    checker = accounts.get_user(g["reviewed_by"]) if g.get("reviewed_by") else None
    g["reviewed_by"] = checker["display_name"] if checker else None
    g["check_due"] = _check_due(g)
    if me is not None:
        g["can_delete"] = g["can_manage_link"] = can_delete(g, me)
        g["is_mine"] = g.get("owner_id") == me["id"]
    for s in g.get("steps", []):
        s["image_url"] = step_image_url(s["id"], int(s["created_at"])) if s["has_shot"] else None
    g["downloads"] = {what: f"/api/guides/{g['id']}/open/{what}?k={_sig('open', g['id'])}" for what in OPENERS}
    g["embed_url"] = f"{g['share_url']}?embed=1"
    g["translations"] = [{"id": t["id"], "language": t["language"], "share_url": share_url(t)}
                         for t in db_translations(g["id"]) if me is None or can_view(t, me)]
    src = db.get_guide(g["source_id"], with_steps=False) if g.get("source_id") else None
    g["source"] = ({"id": src["id"], "title": src["title"], "share_url": share_url(src),
                    "stale": src["updated_at"] > (g.get("translated_at") or 0)}
                   if src and (me is None or can_view(src, me)) else None)
    return g


def _check_due(g: dict) -> bool:
    return bool(g.get("review_due")) and g["review_due"] <= time.time()


def db_translations(guide_id: str) -> list[dict]:
    with db.conn() as c:
        return [dict(r) for r in c.execute(
            """SELECT id, share_id, language, library, owner_id FROM guides
               WHERE source_id=? AND deleted_at IS NULL ORDER BY language""", (guide_id,))]


def checkpoint(guide_id: str, me: dict, reason: str, force: bool = False):
    history.checkpoint(guide_id, me.get("id"), reason, force)


def must_guide(guide_id: str, me: dict) -> dict:
    g = db.get_guide(guide_id)
    if not g or not can_view(g, me):
        raise HTTPException(404, "Guide not found")
    return g


def must_step(step_id: str, me: dict) -> dict:
    s = db.get_step(step_id)
    if not s:
        raise HTTPException(404, "Step not found")
    must_guide(s["guide_id"], me)
    return s


# ---------- Accounts ----------

class SetupIn(BaseModel):
    setup_key: str
    username: str
    password: str
    display_name: str = ""
    team: str = ""


class LoginIn(BaseModel):
    username: str
    password: str
    device: str = "Web browser"


def _acct(fn, *a, **kw):
    try:
        return fn(*a, **kw)
    except accounts.AccountError as e:
        raise HTTPException(e.status, str(e))


@app.get("/api/auth", responses=returns(schemas.SetupStatus, signed_in=False))
def auth_status():
    """Public: whether first-time setup is needed."""
    return {"setup_needed": accounts.count_users() == 0}


@app.post("/api/auth/setup", responses=returns(schemas.SignedIn, 400, 403, 409, signed_in=False))
def setup(body: SetupIn):
    """Create the first admin. Needs the setup key from the server log (or TRAILMARK_TOKEN)."""
    if accounts.count_users() > 0:
        raise HTTPException(409, "Setup is already done. Sign in instead.")
    if not secrets.compare_digest(body.setup_key.strip(), TOKEN):
        raise HTTPException(403, "That setup key is wrong. It is in the server log (docker logs trailmark).")
    user, _ = _acct(accounts.create_user, body.username, body.display_name, body.team, True, body.password)
    with db.conn() as c:  # guides made before accounts belong to the first admin
        c.execute("UPDATE guides SET owner_id=? WHERE owner_id IS NULL", (user["id"],))
    _, token = _acct(accounts.login, body.username, body.password, "Web browser")
    return {"user": user, "token": token}


@app.post("/api/auth/login", responses=returns(schemas.SignedIn, 401, 429, signed_in=False))
def login(body: LoginIn):
    user, token = _acct(accounts.login, body.username, body.password, body.device)
    return {"user": user, "token": token}


@app.post("/api/auth/logout", responses=returns(schemas.Ok))
def logout(authorization: str = Header(default="", include_in_schema=False), me: dict = Depends(auth)):
    accounts.logout(authorization.removeprefix("Bearer ").strip())
    return {"ok": True}


@app.get("/api/auth/invite/{invite}", responses=returns(schemas.Invited, 410, signed_in=False))
def invite_info(invite: str):
    u = accounts.invite_user(invite)
    if not u:
        raise HTTPException(410, "This link has expired or was already used. Ask an admin for a new one.")
    return {"username": u["username"], "display_name": u["display_name"]}


class InviteAccept(BaseModel):
    password: str
    device: str = "Web browser"


@app.post("/api/auth/invite/{invite}", responses=returns(schemas.SignedIn, 400, 410, signed_in=False))
def invite_accept(invite: str, body: InviteAccept):
    u = _acct(accounts.accept_invite, invite, body.password)
    _, token = _acct(accounts.login, u["username"], body.password, body.device)
    return {"user": accounts.public(u), "token": token}


@app.get("/api/me", responses=returns(schemas.Me))
def me_info(me: dict = Depends(auth)):
    return {**accounts.public(me), "devices": [] if me.get("system") or me.get("key_id") else accounts.list_tokens(me["id"])}


class PasswordIn(BaseModel):
    current: str
    password: str


@app.put("/api/me/password", responses=returns(schemas.PasswordChanged, 400))
def me_password(body: PasswordIn, authorization: str = Header(default=""), me: dict = Depends(auth)):
    """Changes the password and signs out your other devices."""
    if me.get("system"):
        raise HTTPException(400, "The server key has no password.")
    out = _acct(accounts.change_password, me["id"], body.current, body.password,
                authorization.removeprefix("Bearer ").strip())
    return {"ok": True, "signed_out": out}


@app.delete("/api/me/devices/{token_id}", responses=returns(schemas.Ok))
def me_revoke(token_id: str, me: dict = Depends(auth)):
    if not me.get("system"):
        accounts.revoke_token(me["id"], token_id)
    return {"ok": True}


class KeyIn(BaseModel):
    name: str
    access: Literal["read", "draft", "write"] = Field(
        "read", description="read: look at guides. draft: also write private guides of your own. "
                            "write: also change guides the way you can in the editor.")
    expires_in_days: int | None = Field(None, ge=1, le=3650, description="Leave out for a key that doesn't expire")


@app.get("/api/keys", responses=returns(list[schemas.ApiKey]))
def list_keys(me: dict = Depends(auth)):
    """Your API keys. An API key can't call this."""
    return [] if me.get("system") else api_keys.list_keys(me["id"])


@app.post("/api/keys", responses=returns(schemas.NewApiKey, 400))
def add_key(body: KeyIn, me: dict = Depends(auth)):
    """Make an API key that acts as you, with less access. The key is only in this response."""
    if me.get("system"):
        raise HTTPException(400, "Sign in as a person to make API keys.")
    info, key = api_keys.create(me["id"], body.name, body.access, body.expires_in_days)
    return {**info, "key": key}


@app.delete("/api/keys/{key_id}", responses=returns(schemas.Ok))
def delete_key(key_id: str, me: dict = Depends(auth)):
    """Revoke a key. It stops working right away."""
    if not me.get("system"):
        api_keys.revoke(me["id"], key_id)
    return {"ok": True}


def invite_url(invite: str) -> str:
    return f"{PUBLIC_URL}/app/#/invite/{invite}"


class UserIn(BaseModel):
    username: str
    display_name: str = ""
    team: str = ""
    is_admin: bool = False


class UserPatch(BaseModel):
    display_name: str | None = None
    team: str | None = None
    is_admin: bool | None = None
    disabled: bool | None = None


@app.get("/api/admin/users", responses=returns(list[schemas.User]))
def admin_users(me: dict = Depends(admin)):
    return accounts.list_users()


@app.post("/api/admin/users", responses=returns(schemas.UserInvited, 400, 409))
def admin_add_user(body: UserIn, me: dict = Depends(admin)):
    user, invite = _acct(accounts.create_user, body.username, body.display_name, body.team, body.is_admin)
    return {"user": user, "invite_url": invite_url(invite)}


@app.patch("/api/admin/users/{user_id}", responses=returns(schemas.User, 400, 404))
def admin_patch_user(user_id: str, body: UserPatch, me: dict = Depends(admin)):
    if not accounts.get_user(user_id):
        raise HTTPException(404, "No such user")
    if user_id == me["id"] and (body.disabled or body.is_admin is False):
        raise HTTPException(400, "You can't disable yourself or remove your own admin rights.")
    return accounts.update_user(user_id, body.model_dump())


@app.post("/api/admin/users/{user_id}/invite", responses=returns(schemas.InviteLink, 404))
def admin_reinvite(user_id: str, me: dict = Depends(admin)):
    """A new sign-up / password-reset link. Signs the person out of every device."""
    if not accounts.get_user(user_id):
        raise HTTPException(404, "No such user")
    return {"invite_url": invite_url(accounts.new_invite(user_id))}


def _leaver(user_id: str) -> dict:
    u = accounts.get_user(user_id)
    if not u:
        raise HTTPException(404, "No such user")
    # Private guides are private from admins too, so this only opens up once the person can no longer sign in.
    if not u["disabled"]:
        raise HTTPException(409, "Disable this person first. Only the guides of someone who left can be handed over.")
    return u


@app.get("/api/admin/users/{user_id}/handover", responses=returns(schemas.Owned, 404, 409))
def handover_info(user_id: str, me: dict = Depends(admin)):
    """How much a disabled person still owns: private and shared guides, guides in the trash, and Pages."""
    _leaver(user_id)
    return db.owned_counts(user_id)


class HandoverIn(BaseModel):
    to: str


@app.post("/api/admin/users/{user_id}/handover", responses=returns(schemas.HandedOver, 400, 404, 409))
def handover(user_id: str, body: HandoverIn, me: dict = Depends(admin)):
    """Make someone else the owner of everything a disabled person has. Private guides stay private, to the new owner."""
    _leaver(user_id)
    to = accounts.get_user(body.to)
    if not to or to["disabled"]:
        raise HTTPException(400, "Pick someone with an active account.")
    moved = db.owned_counts(user_id)
    db.hand_over(user_id, to["id"])
    return {"moved": moved, "to": accounts.public(to)}


@app.get("/api/teams", responses=returns(list[str]))
def list_teams(me: dict = Depends(auth)):
    return db.teams()


# ---------- Guides ----------

@app.get("/api/ping", responses=returns(schemas.Ping))
def ping(me: dict = Depends(auth)):
    return {"ok": True, "app": "trailmark", "ai": ai.info(), "user": accounts.public(me),
            "access": me.get("key_access", "full")}


class GuideIn(BaseModel):
    title: str = ""
    start_url: str = ""
    description: str | None = None
    library: str | None = None
    team: str | None = None
    folder: str | None = None


class NewStep(BaseModel):
    text: str = Field(min_length=1, max_length=4000,
                      description="One action. Put on-screen labels in **bold** and typed values in `backticks`")
    tip: str = Field("", max_length=4000)
    image: str | None = Field(None, max_length=20_000_000,
                              description="A screenshot as base64 (PNG, JPEG or WebP), with or without a data: prefix")


class NewGuide(GuideIn):
    steps: list[NewStep] = Field([], max_length=200)


def clean_folder(f: str | None) -> str | None:
    if f is None:
        return None
    return "/".join(p.strip() for p in f.strip().strip("/").split("/") if p.strip())[:120]


@app.get("/api/guides", responses=returns(list[schemas.GuideSummary]))
def list_guides(library: str | None = None, team: str | None = None, q: str | None = None,
                folder: str | None = None, check_due: bool = False, me: dict = Depends(auth)):
    """The guides you can see. `q` searches titles, summaries, step text and tips; `folder` includes subfolders;
    `check_due` keeps only guides whose "check again" date has passed."""
    out = []
    for g in db.list_guides(me["id"], library, team, see_all=bool(me.get("system")), q=q, folder=folder,
                            review_due=check_due):
        g["link_on"] = bool(g["link_on"])
        g["check_due"] = _check_due(g)
        g["share_url"] = share_url(g)
        g["markdown_url"] = markdown_url(g)
        g["racky_published"] = bool(g.get("racky_note_id"))
        g["cover_url"] = step_image_url(g["cover_step"]) if g.get("cover_step") else None
        g["is_mine"] = g.get("owner_id") == me["id"]
        out.append({k: v for k, v in g.items() if not k.startswith(("racky_", "deleted_")) and k not in ("recorded_by", "reviewed_by")})
    return out


@app.post("/api/guides", responses=returns(schemas.Guide, 400))
def create_guide(body: NewGuide, me: dict = Depends(auth)):
    """Create a guide. Recorders send only a title and add steps as they happen; scripts and AI tools can send the
    whole guide at once in `steps`. If any part is wrong, nothing is created."""
    return with_urls(make_guide(body, me), me)


def make_guide(body: NewGuide, me: dict) -> dict:
    library = body.library or ("shared" if me.get("system") else "private")
    if library not in ("private", "shared"):
        raise HTTPException(400, "library is private or shared")
    draft_only_private(library, me)
    pictures = [_decode_picture(s.image, i) for i, s in enumerate(body.steps, 1)]
    g = db.create_guide(body.title.strip() or time.strftime("Recording %b %d, %H:%M"), body.start_url,
                        owner_id=me["id"], library=library, team=(body.team or me.get("team") or "").strip())
    try:
        db.update_guide(g["id"], {"folder": clean_folder(body.folder) or None, "description": body.description})
        for s, picture in zip(body.steps, pictures):
            step = db.add_step(g["id"], {"kind": "note", "text": s.text.strip(), "tip": s.tip.strip(),
                                         "has_shot": bool(picture)})
            if picture:
                if privacy.AUTO and privacy.available():
                    step = db.update_step(step["id"], {"redactions": _find_boxes(g["id"], step, picture)})
                images.save_upload(step, picture)
    except Exception:
        db.delete_guide(g["id"])
        raise
    return db.get_guide(g["id"])


def draft_only_private(library: str, me: dict):
    if library == "shared" and me.get("key_access") == "draft":
        raise HTTPException(403, "This API key can only make private drafts. Share the guide from the editor.")


def _to_jpeg(raw: bytes) -> tuple[bytes, int, int]:
    """An uploaded picture as a JPEG, with its size. Raises if it isn't a picture."""
    from PIL import Image
    img = Image.open(io.BytesIO(raw)).convert("RGB")
    buf = io.BytesIO()
    img.save(buf, "JPEG", quality=88)
    return buf.getvalue(), img.width, img.height


def _decode_picture(image: str | None, n: int) -> bytes | None:
    if not image:
        return None
    if image.startswith("data:"):
        image = image.partition(",")[2]
    try:
        return _to_jpeg(base64.b64decode(image))[0]
    except Exception:
        raise HTTPException(400, f"The image in step {n} isn't a base64 picture.")


@app.get("/api/guides/{guide_id}", responses=returns(schemas.Guide, 404))
def get_guide(guide_id: str, me: dict = Depends(auth)):
    return with_urls(must_guide(guide_id, me), me)


@app.patch("/api/guides/{guide_id}", responses=returns(schemas.Guide, 400, 404))
def patch_guide(guide_id: str, body: GuideIn, me: dict = Depends(auth)):
    g = must_guide(guide_id, me)
    checkpoint(guide_id, me, "Edited")
    fields = {"title": body.title or None, "description": body.description, "team": body.team,
              "folder": clean_folder(body.folder)}
    if body.library and body.library != g["library"]:
        if body.library not in ("private", "shared"):
            raise HTTPException(400, "library is private or shared")
        if g["owner_id"] != me["id"] and not me.get("system"):
            raise HTTPException(403, "Only the person who made this guide can move it between libraries.")
        draft_only_private(body.library, me)
        fields["library"] = body.library
    db.update_guide(guide_id, fields)
    return with_urls(must_guide(guide_id, me), me)


@app.delete("/api/guides/{guide_id}", responses=returns(schemas.Ok, 404))
def delete_guide(guide_id: str, me: dict = Depends(auth)):
    """Moves the guide to the trash, where it can be restored for TRAILMARK_TRASH_DAYS days. Its link stops working."""
    g = must_guide(guide_id, me)
    if not can_delete(g, me):
        raise HTTPException(403, "Only the person who made this guide, or an admin, can delete it.")
    db.trash_guide(guide_id, me["id"])
    return {"ok": True}


# ---------- Trash ----------

def _delete_for_good(guide_id: str):
    old_steps = history.step_ids_ever(guide_id)
    db.delete_guide(guide_id)
    history.purge_trash(old_steps)


def _empty_expired():
    for gid in db.expired_trash(TRASH_DAYS):
        _delete_for_good(gid)


async def _empty_trash_loop():
    while True:
        try:
            await asyncio.to_thread(_empty_expired)
        except Exception as e:  # try again next time rather than stop for good
            print(f"Emptying the trash failed: {e!r}", flush=True)
        await asyncio.sleep(3600)


def _must_trashed(guide_id: str, me: dict) -> dict:
    g = db.get_guide(guide_id, with_steps=False, trashed=True)
    if not g or not g["deleted_at"] or not can_delete(g, me):
        raise HTTPException(404, "That guide isn't in your trash.")
    return g


@app.get("/api/trash", responses=returns(schemas.Trash))
def list_trash(me: dict = Depends(auth)):
    """Deleted guides you can bring back: your own, and shared ones if you are an admin."""
    out = [{**g, "expires_at": g["deleted_at"] + TRASH_DAYS * 86400, "is_mine": g["owner_id"] == me["id"]}
           for g in db.list_trash(me["id"], bool(me.get("is_admin")), see_all=bool(me.get("system")))]
    return {"days": TRASH_DAYS, "guides": out}


@app.post("/api/trash/{guide_id}/restore", responses=returns(schemas.Guide, 404))
def restore_guide(guide_id: str, me: dict = Depends(auth)):
    _must_trashed(guide_id, me)
    db.untrash_guide(guide_id)
    return with_urls(must_guide(guide_id, me), me)


@app.delete("/api/trash/{guide_id}", responses=returns(schemas.Ok, 404))
def delete_for_good(guide_id: str, me: dict = Depends(auth)):
    """Removes the guide, its history and its pictures. This can't be undone."""
    _must_trashed(guide_id, me)
    _delete_for_good(guide_id)
    return {"ok": True}


# ---------- Share link: turn off, turn on, replace ----------

class LinkIn(BaseModel):
    on: bool | None = None
    replace: bool = False


@app.put("/api/guides/{guide_id}/link", responses=returns(schemas.Guide, 404))
def guide_link(guide_id: str, body: LinkIn, me: dict = Depends(auth)):
    """`{on: false}` stops the share link, embeds and downloads. `{replace: true}` makes a new link and stops the old one."""
    g = must_guide(guide_id, me)
    if not can_delete(g, me):
        raise HTTPException(403, "Only the person who made this guide, or an admin, can change its link.")
    db.set_link("guides", guide_id, body.on, body.replace)
    return with_urls(must_guide(guide_id, me), me)


# ---------- "Check this guide again" reminders ----------

class ReviewIn(BaseModel):
    days: int


@app.put("/api/guides/{guide_id}/review", responses=returns(schemas.Guide, 400, 404))
def set_review(guide_id: str, body: ReviewIn, me: dict = Depends(auth)):
    """Ask for the guide to be checked every `days` days. 0 turns the reminder off."""
    must_guide(guide_id, me)
    if not 0 <= body.days <= 3650:
        raise HTTPException(400, "days is 0 (never) to 3650")
    db.set_review(guide_id, body.days)
    return with_urls(must_guide(guide_id, me), me)


@app.post("/api/guides/{guide_id}/reviewed", responses=returns(schemas.Guide, 404))
def mark_reviewed(guide_id: str, me: dict = Depends(auth)):
    """The guide is still correct: note who checked it and start the wait for the next check."""
    must_guide(guide_id, me)
    db.mark_reviewed(guide_id, me["id"])
    return with_urls(must_guide(guide_id, me), me)


@app.post("/api/guides/{guide_id}/steps", responses=returns(schemas.StepAdded, 400, 404))
async def add_step(guide_id: str, event: str = Form(...), screenshot: UploadFile | None = File(default=None), me: dict = Depends(auth)):
    """Recorders post one raw event (+ screenshot). The server writes the step text."""
    must_guide(guide_id, me)
    try:
        ev = json.loads(event)
    except json.JSONDecodeError:
        raise HTTPException(400, "event must be JSON")
    if ev.get("kind") not in ("click", "type", "select", "key", "navigate", "drag", "scroll"):
        raise HTTPException(400, "unknown event kind")
    raw = await screenshot.read() if screenshot else None
    fields = dict(kind=ev["kind"], text=ev.get("text") or describe(ev), target=ev.get("target") or {},
                  click_x=ev.get("click_x"), click_y=ev.get("click_y"), vw=ev.get("vw"), vh=ev.get("vh"),
                  url=ev.get("url", ""), page_title=ev.get("page_title", ""))

    last = db.last_step(guide_id)
    sel = (ev.get("target") or {}).get("selector")
    # Merge into the previous step when it was the same field: "click the field" + "type into it", or
    # repeated change events while typing (date pickers fire one per segment).
    if (ev["kind"] in ("type", "select") and last and last["kind"] in ("click", "type", "select") and sel
            and last["target"].get("selector") == sel and time.time() - last["created_at"] < MERGE_WINDOW):
        # Merge "click the field" + "type into it" into one step, keeping the click position.
        fields.update(click_x=fields["click_x"] if fields["click_x"] is not None else last["click_x"],
                      click_y=fields["click_y"] if fields["click_y"] is not None else last["click_y"])
        if raw:
            fields["has_shot"] = True
        step = db.update_step(last["id"], fields)
        merged = True
    else:
        fields["has_shot"] = bool(raw)
        step = db.add_step(guide_id, fields)
        merged = False
    if raw:
        if privacy.AUTO and privacy.available():
            # Enforced redaction: blur what OCR finds before the picture is ever served.
            step = db.update_step(step["id"], {"redactions": await _auto_boxes(guide_id, step, raw)})
        images.save_upload(step, raw)
    return {"step": step, "merged": merged}


def _terms(guide_id: str) -> list[str]:
    """What else to look for: values typed in this guide and colleagues' full names."""
    g = db.get_guide(guide_id)
    names = [u["display_name"] for u in accounts.list_users() if " " in (u["display_name"] or "")]
    return privacy.typed_values(g["steps"] if g else []) + names


async def _auto_boxes(guide_id: str, step: dict, raw: bytes) -> list[dict]:
    return await asyncio.to_thread(_find_boxes, guide_id, step, raw)


def _find_boxes(guide_id: str, step: dict, raw: bytes) -> list[dict]:
    from PIL import Image
    found = privacy.find(Image.open(io.BytesIO(raw)), _terms(guide_id))
    keep = step.get("redactions") or []
    return keep + [{k: f[k] for k in ("x", "y", "w", "h")} for f in privacy.new_boxes(found, keep)]


class Box(BaseModel):
    x: float
    y: float
    w: float
    h: float


class Shape(BaseModel):
    type: str
    x: float = 0
    y: float = 0
    w: float = 0
    h: float = 0
    x1: float = 0
    y1: float = 0
    x2: float = 0
    y2: float = 0
    text: str = ""
    color: str = "orange"


class StepPatch(BaseModel):
    text: str | None = None
    tip: str | None = None
    highlight: bool | None = None
    redactions: list[Box] | None = None
    annotations: list[Shape] | None = None
    crop: Box | None = None
    clear_crop: bool = False


def _shape(s: Shape) -> dict | None:
    c = lambda v: min(max(float(v), 0.0), 1.0)  # noqa: E731
    color = s.color if s.color in ("orange", "red", "blue", "green", "black") else "orange"
    if s.type == "box":
        return {"type": "box", **_clamp(Box(x=s.x, y=s.y, w=s.w, h=s.h)), "color": color}
    if s.type == "arrow":
        return {"type": "arrow", "x1": c(s.x1), "y1": c(s.y1), "x2": c(s.x2), "y2": c(s.y2), "color": color}
    if s.type == "text" and s.text.strip():
        return {"type": "text", "x": c(s.x), "y": c(s.y), "text": s.text.strip()[:200], "color": color}
    return None


def _clamp(b: Box) -> dict:
    x, y = min(max(b.x, 0.0), 1.0), min(max(b.y, 0.0), 1.0)
    return {"x": x, "y": y, "w": min(max(b.w, 0.0), 1.0 - x), "h": min(max(b.h, 0.0), 1.0 - y)}


@app.patch("/api/steps/{step_id}", responses=returns(schemas.StepWithImage, 404))
def patch_step(step_id: str, body: StepPatch, me: dict = Depends(auth)):
    s = must_step(step_id, me)
    checkpoint(s["guide_id"], me, "Edited")
    fields = body.model_dump(exclude={"redactions", "annotations", "crop"})
    if body.redactions is not None:
        fields["redactions"] = [_clamp(b) for b in body.redactions][:50]
    if body.annotations is not None:
        fields["annotations"] = [x for x in (_shape(a) for a in body.annotations[:50]) if x]
    if body.crop is not None:
        fields["crop"] = _clamp(body.crop)
    step = db.update_step(step_id, fields)
    if body.redactions is not None or body.annotations is not None or body.crop is not None or body.clear_crop:
        images.render(step)
    return with_step_url(step)


def with_step_url(step: dict) -> dict:
    step["image_url"] = step_image_url(step["id"], int(time.time())) if step["has_shot"] else None
    return step


@app.put("/api/steps/{step_id}/screenshot", responses=returns(schemas.StepWithImage, 400, 404))
async def replace_screenshot(step_id: str, screenshot: UploadFile = File(...), me: dict = Depends(auth)):
    """Swap in another picture (e.g. a cleaner one). The click highlight and blurred areas are dropped."""
    s = must_step(step_id, me)
    checkpoint(s["guide_id"], me, "Before replacing a picture", force=True)
    raw = await screenshot.read()
    try:
        picture, width, height = _to_jpeg(raw)
    except Exception:
        raise HTTPException(400, "That file isn't an image")
    history.keep_picture(s)  # so restoring an older version brings it back
    step = db.update_step(step_id, {"has_shot": True, "redactions": [], "annotations": [], "clear_crop": True,
                                    "clear_click": True, "shot_id": uuid.uuid4().hex, "vw": width, "vh": height})
    images.save_upload(step, picture)
    return with_step_url(step)


class ManualStep(BaseModel):
    text: str = "New step"
    after: str | None = None


@app.post("/api/guides/{guide_id}/steps/manual", responses=returns(schemas.StepWithImage, 404))
def add_manual_step(guide_id: str, body: ManualStep, me: dict = Depends(auth)):
    """A step you write yourself (no screenshot), optionally right after another step."""
    must_guide(guide_id, me)
    step = db.add_step(guide_id, {"kind": "note", "text": body.text.strip() or "New step"}, after=body.after)
    return with_step_url(step)


@app.delete("/api/steps/{step_id}", responses=returns(schemas.Ok, 404))
def delete_step(step_id: str, me: dict = Depends(auth)):
    s = must_step(step_id, me)
    checkpoint(s["guide_id"], me, "Before deleting a step", force=True)
    history.trash_shots(step_id)  # kept so restoring an older version brings the picture back
    db.delete_step(step_id)
    return {"ok": True}


class Order(BaseModel):
    step_ids: list[str]


@app.put("/api/guides/{guide_id}/order", responses=returns(schemas.Guide, 404))
def reorder(guide_id: str, body: Order, me: dict = Depends(auth)):
    must_guide(guide_id, me)
    checkpoint(guide_id, me, "Reordered")
    db.reorder(guide_id, body.step_ids)
    return with_urls(must_guide(guide_id, me), me)


class BulkStep(BaseModel):
    id: str
    text: str
    tip: str = ""


class Bulk(BaseModel):
    title: str | None = None
    description: str | None = None
    steps: list[BulkStep] = []


@app.put("/api/guides/{guide_id}/bulk", responses=returns(schemas.Guide, 404))
def bulk(guide_id: str, body: Bulk, me: dict = Depends(auth)):
    """Set title/summary and many step texts at once (used to apply or undo AI polish)."""
    g = must_guide(guide_id, me)
    checkpoint(guide_id, me, "Before a bulk edit", force=True)
    mine = {s["id"] for s in g["steps"]}
    db.update_guide(guide_id, {"title": body.title, "description": body.description})
    for s in body.steps:
        if s.id in mine:
            db.update_step(s.id, {"text": s.text, "tip": s.tip})
    return with_urls(must_guide(guide_id, me), me)


# ---------- AI polish (background job with progress) ----------

JOBS: dict[str, dict] = {}


@app.get("/api/ai", responses=returns(schemas.AI))
def ai_info(me: dict = Depends(auth)):
    return ai.info()


def _job_view(job: dict) -> dict:
    active = [j for j in JOBS.values() if j["status"] in ("queued", "running")]
    out = {k: v for k, v in job.items() if k not in ("user_id",)}
    out["others"] = max(0, len(active) - (1 if job in active else 0))  # other guides sharing the AI right now
    return out


@app.post("/api/guides/{guide_id}/polish", responses=returns(schemas.Job, 400, 404))
async def polish(guide_id: str, me: dict = Depends(auth)):
    g = must_guide(guide_id, me)
    if ai.PROVIDER == "none":
        raise HTTPException(400, "AI is turned off on this server (TRAILMARK_AI=none)")
    for j in JOBS.values():  # already being polished (maybe by a colleague): show that job
        if j["guide_id"] == guide_id and j["status"] in ("queued", "running"):
            return _job_view(j)
    for k in [k for k, j in JOBS.items() if j["status"] not in ("queued", "running") and j["ended"] < time.time() - 3600]:
        JOBS.pop(k)
    job = {"id": uuid.uuid4().hex, "guide_id": guide_id, "user_id": me["id"], "status": "queued", "done": 0,
           "total": len(g["steps"]) + 1, "error": None, "ended": None,
           # What to put back on Undo. Filled in as things change, so it never holds something a person wrote since.
           "before": {"title": None, "description": None, "steps": []}}
    JOBS[job["id"]] = job
    asyncio.create_task(_run_polish(g, job))
    return _job_view(job)


async def _run_polish(g: dict, job: dict):
    try:
        steps = g["steps"]
        new_texts = []
        for i, s in enumerate(steps):
            seen = {"text": s["text"], "tip": s["tip"]}
            now = db.get_step(s["id"])
            if not now or {"text": now["text"], "tip": now["tip"]} != seen:  # deleted or edited while we were busy
                if now:
                    new_texts.append(now["text"])
                job["done"] = i + 1
                continue
            f = images.served_file(now)
            img = f.read_bytes() if f else None
            res = await ai.polish_step(s, new_texts[-1] if new_texts else "",
                                       steps[i + 1]["text"] if i + 1 < len(steps) else "", img)
            job["status"] = "running"
            if not job["before"]["steps"]:  # just before the first change, so "History" can bring the old text back
                history.checkpoint(g["id"], job["user_id"], "Before AI polish", force=True)
            if db.update_unless_edited("steps", s["id"], seen, res):
                job["before"]["steps"].append({"id": s["id"], **seen})
            now = db.get_step(s["id"])
            if now:
                new_texts.append(now["text"])
            job["done"] = i + 1
        if new_texts:
            meta = await ai.title_guide([{"text": t} for t in new_texts])
            for k, new in (("title", meta["title"]), ("description", meta["summary"])):
                if new and db.update_unless_edited("guides", g["id"], {k: g[k]}, {k: new}):
                    job["before"][k] = g[k]
        job["done"] = job["total"]
        job["status"] = "done"
    except Exception as e:  # report to the editor rather than crash the task
        job["status"] = "error"
        job["error"] = str(e)
    finally:
        job["ended"] = time.time()


@app.get("/api/jobs/{job_id}", responses=returns(schemas.Job, 404))
def get_job(job_id: str, me: dict = Depends(auth)):
    job = JOBS.get(job_id)
    if not job:
        raise HTTPException(404, "Job not found")
    must_guide(job["guide_id"], me)
    return _job_view(job)


# ---------- Racky (notes and doc sites) ----------

@app.get("/api/integrations", responses=returns(schemas.Integrations))
def integrations(me: dict = Depends(auth)):
    return {"racky": racky.info(), "ai": ai.info()}


class PublishIn(BaseModel):
    force: bool = False


@app.post("/api/guides/{guide_id}/racky", responses=returns(schemas.RackyState, 404, 409, 502))
async def racky_publish(guide_id: str, body: PublishIn = PublishIn(), me: dict = Depends(auth)):
    must_guide(guide_id, me)
    try:
        return await racky.publish(guide_id, PUBLIC_URL, force=body.force)
    except racky.RackyError as e:
        if str(e) == "edited_in_racky":
            raise HTTPException(409, "This guide's note was edited in Racky since Trailmark last published it.")
        raise HTTPException(502, str(e))


@app.delete("/api/guides/{guide_id}/racky", responses=returns(schemas.Ok, 404))
async def racky_unlink(guide_id: str, me: dict = Depends(auth)):
    must_guide(guide_id, me)
    await racky.unlink(guide_id)
    return {"ok": True}


# ---------- Folders, views, version history ----------

@app.get("/api/folders", responses=returns(list[str]))
def list_folders(me: dict = Depends(auth)):
    return db.folders(me["id"], see_all=bool(me.get("system")))


@app.get("/api/guides/{guide_id}/stats", responses=returns(schemas.Stats, 404))
def guide_stats(guide_id: str, me: dict = Depends(auth)):
    must_guide(guide_id, me)
    return db.view_stats(guide_id)


@app.get("/api/guides/{guide_id}/versions", responses=returns(list[schemas.Version], 404))
def guide_versions(guide_id: str, me: dict = Depends(auth)):
    must_guide(guide_id, me)
    return history.list_versions(guide_id)


@app.post("/api/guides/{guide_id}/versions/{version_id}/restore", responses=returns(schemas.Guide, 404))
def restore_version(guide_id: str, version_id: str, me: dict = Depends(auth)):
    must_guide(guide_id, me)
    if not history.restore(guide_id, version_id, me.get("id")):
        raise HTTPException(404, "Version not found")
    return with_urls(must_guide(guide_id, me), me)


# ---------- Comments ----------

class CommentIn(BaseModel):
    body: str
    step_id: str | None = None


class CommentPatch(BaseModel):
    resolved: bool


@app.get("/api/guides/{guide_id}/comments", responses=returns(list[schemas.MyComment], 404))
def list_comments(guide_id: str, me: dict = Depends(auth)):
    must_guide(guide_id, me)
    return [{**c, "is_mine": c["user_id"] == me["id"]} for c in db.list_comments(guide_id)]


@app.post("/api/guides/{guide_id}/comments", responses=returns(schemas.MyComment, 400, 404))
def add_comment(guide_id: str, body: CommentIn, me: dict = Depends(auth)):
    g = must_guide(guide_id, me)
    text = body.body.strip()
    if not text:
        raise HTTPException(400, "Write something first.")
    if body.step_id and body.step_id not in {s["id"] for s in g["steps"]}:
        raise HTTPException(400, "That step isn't in this guide.")
    c = db.add_comment(guide_id, body.step_id, me["id"], text[:4000])
    return {**c, "is_mine": True}


def _must_comment(comment_id: str, me: dict) -> dict:
    c = db.get_comment(comment_id)
    if not c:
        raise HTTPException(404, "Comment not found")
    must_guide(c["guide_id"], me)
    return c


@app.patch("/api/comments/{comment_id}", responses=returns(schemas.Comment, 404))
def patch_comment(comment_id: str, body: CommentPatch, me: dict = Depends(auth)):
    """Anyone who can see the guide can resolve a comment (e.g. after fixing what it asks for)."""
    _must_comment(comment_id, me)
    db.set_comment(comment_id, body.resolved)
    return db.get_comment(comment_id)


@app.delete("/api/comments/{comment_id}", responses=returns(schemas.Ok, 404))
def delete_comment(comment_id: str, me: dict = Depends(auth)):
    c = _must_comment(comment_id, me)
    if c["user_id"] != me["id"] and not me.get("is_admin"):
        raise HTTPException(403, "Only the person who wrote it, or an admin, can delete a comment.")
    db.delete_comment(comment_id)
    return {"ok": True}


# ---------- Find private information (OCR) ----------

@app.post("/api/guides/{guide_id}/redact/suggest", responses=returns(schemas.Suggestions, 400, 404))
async def redact_suggest(guide_id: str, me: dict = Depends(auth)):
    """Look for emails, phone and ID numbers, IP addresses, typed values and colleagues' names in every
    screenshot. Returns boxes to blur per step; nothing changes until you accept them."""
    g = must_guide(guide_id, me)
    if not privacy.available():
        raise HTTPException(400, "Text recognition (Tesseract) isn't installed on this server.")
    from PIL import Image
    terms = _terms(guide_id)
    out = []
    for s in g["steps"]:
        raw_p = db.shot_path(s["id"])
        if not s["has_shot"] or not raw_p.exists():
            continue
        found = await asyncio.to_thread(privacy.find, Image.open(raw_p), terms)
        boxes = privacy.new_boxes(found, s["redactions"])
        if boxes:
            out.append({"step_id": s["id"], "boxes": boxes})
    return {"steps": out, "total": sum(len(x["boxes"]) for x in out)}


@app.get("/api/privacy", responses=returns(schemas.Privacy))
def privacy_info(me: dict = Depends(auth)):
    return {"ocr": privacy.available(), "auto": privacy.AUTO and privacy.available()}


# ---------- Translation (a linked copy of the guide in another language) ----------

class TranslateIn(BaseModel):
    language: str


@app.post("/api/guides/{guide_id}/translate", responses=returns(schemas.Job, 400, 404))
async def translate(guide_id: str, body: TranslateIn, me: dict = Depends(auth)):
    g = must_guide(guide_id, me)
    if g.get("source_id"):
        raise HTTPException(400, "This guide is already a translation. Translate the original instead.")
    if ai.PROVIDER == "none":
        raise HTTPException(400, "AI is turned off on this server (TRAILMARK_AI=none)")
    language = body.language.strip()[:40]
    if not language:
        raise HTTPException(400, "Pick a language")
    for j in JOBS.values():
        if j.get("source_id") == guide_id and j.get("language", "").lower() == language.lower() \
                and j["status"] in ("queued", "running"):
            return _job_view(j)
    existing = next((t for t in db_translations(guide_id) if t["language"].lower() == language.lower()), None)
    if existing:
        target = db.get_guide(existing["id"])
        if not can_view(target, me):
            raise HTTPException(409, f"Someone already has a private {language} translation of this guide.")
        checkpoint(target["id"], me, "Before updating the translation", force=True)
    else:
        library = g["library"] if g["owner_id"] == me["id"] or g["library"] == "shared" else "private"
        target = db.create_guide(f"{g['title']} ({language})", g["start_url"], owner_id=me["id"], library=library,
                                 team=g["team"])
        db.update_guide(target["id"], {"source_id": guide_id, "language": language, "folder": g.get("folder") or ""})
    job = {"id": uuid.uuid4().hex, "kind": "translate", "guide_id": target["id"], "source_id": guide_id,
           "language": language, "user_id": me["id"], "status": "queued", "done": 0, "total": len(g["steps"]) + 1,
           "error": None, "ended": None}
    JOBS[job["id"]] = job
    asyncio.create_task(_run_translate(g, target["id"], language, job))
    return _job_view(job)


async def _run_translate(src: dict, target_id: str, language: str, job: dict):
    import shutil
    try:
        new_steps = []
        for i, s in enumerate(src["steps"]):
            res = await ai.translate_step(s, language)
            job["status"] = "running"
            labels = iter(res["labels"])
            ann = [{**a, "text": next(labels, a.get("text", ""))} if a.get("type") == "text" else a
                   for a in s.get("annotations") or []]
            new_steps.append((s, res, ann))
            job["done"] = i + 1
        meta = await ai.translate_title(src["title"], src["description"], language)
        # Swap the steps in one go so the translation never shows half old, half new.
        old = db.get_guide(target_id)
        for s in old["steps"]:
            history.trash_shots(s["id"])
            db.delete_step(s["id"])
        for s, res, ann in new_steps:
            fields = {k: s[k] for k in ("kind", "target", "click_x", "click_y", "vw", "vh", "url", "page_title",
                                        "highlight", "has_shot")}
            step = db.add_step(target_id, {**fields, "text": res["text"], "tip": res["tip"]})
            step = db.update_step(step["id"], {"redactions": s["redactions"], "annotations": ann,
                                               "crop": s.get("crop") or {}})
            if s["has_shot"] and db.shot_path(s["id"]).exists():
                shutil.copyfile(db.shot_path(s["id"]), db.shot_path(step["id"]))
                images.render(step)
        db.update_guide(target_id, {"title": meta["title"], "description": meta["summary"],
                                    "translated_at": src["updated_at"]})  # edits made meanwhile show as newer
        job["done"] = job["total"]
        job["status"] = "done"
    except Exception as e:
        job["status"] = "error"
        job["error"] = str(e)
    finally:
        job["ended"] = time.time()


# ---------- Pages: several guides in one document ----------

class PageIn(BaseModel):
    title: str | None = None
    description: str | None = None
    library: str | None = None
    items: list[dict] | None = None


def can_view_page(p: dict, me: dict) -> bool:
    return p["library"] == "shared" or p["owner_id"] == me["id"] or bool(me.get("system"))


def must_page(page_id: str, me: dict) -> dict:
    p = db.get_page(page_id)
    if not p or not can_view_page(p, me):
        raise HTTPException(404, "Page not found")
    return p


def page_view(p: dict, me: dict) -> dict:
    p = dict(p)
    p["share_url"] = f"{PUBLIC_URL}/p/{p['share_id']}"
    p["link_on"] = bool(p["link_on"])
    p["is_mine"] = p["owner_id"] == me["id"]
    p["can_delete"] = p["is_mine"] or bool(me.get("system")) or (p["library"] == "shared" and bool(me.get("is_admin")))
    p["can_manage_link"] = p["can_delete"]
    items = []
    for it in p["items"]:
        if it.get("type") == "guide":
            g = db.get_guide(it.get("guide_id"), with_steps=False)
            items.append({**it, "title": g["title"] if g and can_view(g, me) else None,
                          "missing": not g, "hidden": bool(g) and not can_view(g, me),
                          "link_off": bool(g) and not g["link_on"]})
        else:
            items.append(it)
    p["items"] = items
    return p


def _clean_items(items: list[dict], me: dict, old: list[dict]) -> list[dict]:
    known = {it.get("guide_id") for it in old if it.get("type") == "guide"}
    out = []
    for it in items[:200]:
        t = it.get("type")
        if t in ("heading", "text"):
            out.append({"type": t, "text": str(it.get("text") or "")[:(200 if t == "heading" else 8000)]})
        elif t == "guide":
            g = db.get_guide(str(it.get("guide_id")), with_steps=False, trashed=True)
            # You can add guides you can see; one a colleague added earlier stays even if it is private to them,
            # and one in the trash keeps its place in case it is restored.
            if g and (g["id"] in known or (can_view(g, me) and not g["deleted_at"])):
                out.append({"type": "guide", "guide_id": g["id"]})
    return out


@app.get("/api/pages", responses=returns(list[schemas.PageSummary]))
def list_pages(me: dict = Depends(auth)):
    out = []
    for p in db.list_pages(me["id"], see_all=bool(me.get("system"))):
        out.append({**page_view(p, me), "guide_count": sum(1 for i in p["items"] if i.get("type") == "guide")})
    return out


@app.post("/api/pages", responses=returns(schemas.Page))
def create_page(body: PageIn, me: dict = Depends(auth)):
    p = db.create_page((body.title or "").strip() or "Untitled page", me["id"], body.library or "private")
    if body.items or body.description:
        db.update_page(p["id"], {"description": body.description,
                                 "items": _clean_items(body.items or [], me, [])})
    return page_view(db.get_page(p["id"]), me)


@app.get("/api/pages/{page_id}", responses=returns(schemas.Page, 404))
def get_page(page_id: str, me: dict = Depends(auth)):
    return page_view(must_page(page_id, me), me)


@app.patch("/api/pages/{page_id}", responses=returns(schemas.Page, 400, 404))
def patch_page(page_id: str, body: PageIn, me: dict = Depends(auth)):
    p = must_page(page_id, me)
    fields = {"title": (body.title or "").strip() or None, "description": body.description}
    if body.library and body.library != p["library"]:
        if body.library not in ("private", "shared"):
            raise HTTPException(400, "library is private or shared")
        if p["owner_id"] != me["id"] and not me.get("system"):
            raise HTTPException(403, "Only the person who made this page can move it between libraries.")
        fields["library"] = body.library
    if body.items is not None:
        fields["items"] = _clean_items(body.items, me, p["items"])
    db.update_page(page_id, fields)
    return page_view(db.get_page(page_id), me)


@app.put("/api/pages/{page_id}/link", responses=returns(schemas.Page, 404))
def page_link(page_id: str, body: LinkIn, me: dict = Depends(auth)):
    """Turn a Page's link on or off, or replace it, as for guides."""
    if not page_view(must_page(page_id, me), me)["can_manage_link"]:
        raise HTTPException(403, "Only the person who made this page, or an admin, can change its link.")
    db.set_link("pages", page_id, body.on, body.replace)
    return page_view(db.get_page(page_id), me)


@app.delete("/api/pages/{page_id}", responses=returns(schemas.Ok, 404))
def delete_page(page_id: str, me: dict = Depends(auth)):
    p = page_view(must_page(page_id, me), me)
    if not p["can_delete"]:
        raise HTTPException(403, "Only the person who made this page, or an admin, can delete it.")
    db.delete_page(page_id)
    return {"ok": True}


# ---------- Public guide pages (anyone with the link) ----------

def _public(share_id: str) -> dict:
    g = db.get_guide(share_id=share_id)
    if not g or not g["link_on"]:
        raise HTTPException(404, "Guide not found")
    return g


def _gone(what: str) -> HTMLResponse:
    """For readers: the same page whether the link was turned off, replaced or never existed."""
    return HTMLResponse(f"""<!DOCTYPE html><html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1"><title>Link not available</title></head>
<body style="font:16px/1.5 system-ui,sans-serif;color:#1d2333;max-width:460px;margin:15vh auto;padding:0 20px">
<h1 style="font-size:22px">This link doesn't work</h1>
<p>The {what} was removed, or its link was turned off or replaced. Ask the person who sent it for a new link.</p>
</body></html>""", 404)


_img_file = images.served_file


ACTIONS = ('<button onclick="print()">Save as PDF</button>'
           '<a href="{base}/export.html">Download HTML</a><a href="{base}/export.docx">Word</a>'
           '<a href="{base}/export.md.zip">Markdown</a>')


def _languages(g: dict) -> str:
    """Links between a guide and its translations, for the share page."""
    import html as _h
    original = db.get_guide(g["source_id"], with_steps=False) if g.get("source_id") else g
    if not original:
        return ""
    family = [original] + [db.get_guide(t["id"], with_steps=False) for t in db_translations(original["id"])]
    family = [x for x in family if x and x["link_on"]]
    if len(family) < 2:
        return ""
    links = []
    for x in family:
        name = x.get("language") or "Original"
        links.append(f"<strong>{_h.escape(name)}</strong>" if x["id"] == g["id"]
                     else f'<a href="/g/{x["share_id"]}">{_h.escape(name)}</a>')
    return f'<span class="langs">🌐 {" · ".join(links)}</span>'


@app.get("/g/{share_id}", response_class=HTMLResponse)
def view(share_id: str, print: int = 0, embed: int = 0):
    try:
        g = _public(share_id)
    except HTTPException:
        return _gone("guide")
    db.count_view(g["id"])
    base = f"/g/{share_id}"
    src = lambda s: f"{base}/img/{s['id']}.jpg?v={int(s['created_at'])}" if _img_file(s) else None  # noqa: E731
    if embed:
        return render_guide(g, src, embed=True, full_url=f"{PUBLIC_URL}{base}")
    web = any(str(s.get("url") or "").startswith(("http://", "https://")) for s in g["steps"])
    guide_me = GUIDE_ME.replace("{base}", base) if web else ""  # only guides recorded in a browser can be replayed
    return render_guide(g, src, guide_me + ACTIONS.format(base=base),
                        auto_print=bool(print), languages_html=_languages(g), markdown_url=f"{base}/guide.md")


@app.get("/g/{share_id}/guide.json")
def view_json(share_id: str):
    """The guide as data, for the browser extension's on-screen walkthrough (Guide me). Addresses come without
    secrets, and recorded names only while the step's text still shows them (see sharing.py)."""
    g = _public(share_id)
    base = f"{PUBLIC_URL}/g/{share_id}"
    steps = []
    for s in g["steps"]:
        steps.append({"id": s["id"], "kind": s["kind"], "text": s["text"], "tip": s["tip"],
                      "url": sharing.public_address(s["url"]),
                      "target": sharing.public_target(s),
                      "image_url": f"{base}/img/{s['id']}.jpg" if _img_file(s) else None})
    return {"title": g["title"], "description": g["description"], "start_url": sharing.public_address(g["start_url"]),
            "share_url": base, "steps": steps}


def guide_markdown(g: dict, site: str) -> str:
    """The guide as Markdown with full image links. Only what the share page shows: no page addresses, recorded
    labels or notes about blurred areas. With the share link off, only signed-in callers get here, and the images use
    signed addresses."""
    src = lambda s: f"/g/{g['share_id']}/img/{s['id']}.jpg" if g["link_on"] else step_image_url(s["id"])  # noqa: E731
    return render_markdown(g, lambda s: site + src(s) if _img_file(s) else None)


@app.get("/g/{share_id}/guide.md", response_class=PlainTextResponse)
def view_markdown(share_id: str, request: Request):
    """The guide as plain Markdown, for AI assistants and scripts. Anyone with the link can read it."""
    return PlainTextResponse(guide_markdown(_public(share_id), site_url(request)),
                             media_type="text/markdown; charset=utf-8", headers={"Cache-Control": "no-cache"})


@app.get("/g/{share_id}/img/{step_id}.jpg")
def view_img(share_id: str, step_id: str):
    g = _public(share_id)
    step = next((s for s in g["steps"] if s["id"] == step_id), None)
    f = _img_file(step) if step else None
    if not f:
        raise HTTPException(404)
    return FileResponse(f, media_type="image/jpeg", headers={"Cache-Control": "no-cache"})


def _slug(title: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", title.lower()).strip("-")[:60] or "guide"


def _export_html(g: dict) -> Response:
    def data_uri(s):
        f = _img_file(s)
        return "data:image/jpeg;base64," + base64.b64encode(f.read_bytes()).decode() if f else None

    page = render_guide(g, data_uri, '<button onclick="print()">Save as PDF</button>')
    return Response(page, media_type="text/html",
                    headers={"Content-Disposition": f'attachment; filename="{_slug(g["title"])}.html"'})


def _export_docx(g: dict) -> Response:
    return Response(render_docx(g, _img_file),
                    media_type="application/vnd.openxmlformats-officedocument.wordprocessingml.document",
                    headers={"Content-Disposition": f'attachment; filename="{_slug(g["title"])}.docx"'})


@app.get("/p/{share_id}", response_class=HTMLResponse)
def view_page(share_id: str, print: int = 0):
    """A Page: anyone with the link can read it, like a guide's share link."""
    p = db.get_page(share_id=share_id)
    if not p or not p["link_on"]:
        return _gone("page")
    sections = []
    for it in p["items"]:
        if it.get("type") == "guide":
            g = db.get_guide(it.get("guide_id"))
            if not g or not g["link_on"]:
                continue  # deleted, or its link is off: nobody without an account sees it, here included
            db.count_view(g["id"])
            base = f"/g/{g['share_id']}"
            sections.append({"type": "guide", "guide": g,
                             "img_src": (lambda b: lambda s: f"{b}/img/{s['id']}.jpg?v={int(s['created_at'])}"
                                         if _img_file(s) else None)(base)})
        elif it.get("type") in ("heading", "text"):
            sections.append(it)
    return render_page(p, sections, '<button onclick="print()">Save as PDF</button>', auto_print=bool(print))


def _export_md(g: dict) -> Response:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        names = {}
        for i, s in enumerate(g["steps"], 1):
            f = _img_file(s)
            if f:
                names[s["id"]] = f"images/step-{i:02d}.jpg"
                z.write(f, names[s["id"]])
        z.writestr("README.md", render_markdown(g, lambda s: names.get(s["id"])))
    return Response(buf.getvalue(), media_type="application/zip",
                    headers={"Content-Disposition": f'attachment; filename="{_slug(g["title"])}.zip"'})


@app.get("/g/{share_id}/export.html")
def export_html(share_id: str):
    return _export_html(_public(share_id))


@app.get("/g/{share_id}/export.docx")
def export_docx(share_id: str):
    return _export_docx(_public(share_id))


@app.get("/g/{share_id}/export.md.zip")
def export_md(share_id: str):
    return _export_md(_public(share_id))


def _open_view(g: dict, auto_print: bool = False) -> HTMLResponse:
    src = lambda s: step_image_url(s["id"]) if _img_file(s) else None  # noqa: E731
    return HTMLResponse(render_guide(g, src, '<button onclick="print()">Save as PDF</button>', auto_print=auto_print))


OPENERS = {"view": _open_view, "pdf": lambda g: _open_view(g, True), "export.docx": _export_docx,
           "export.html": _export_html, "export.md.zip": _export_md}


@app.get("/api/guides/{guide_id}/open/{what}")
def open_guide(guide_id: str, what: str, k: str = ""):
    """View or download a guide from the editor, also while its share link is off. Addresses come from `downloads`."""
    _check_sig("open", guide_id, k)
    g = db.get_guide(guide_id)
    if not g or what not in OPENERS:
        raise HTTPException(404, "Guide not found")
    return OPENERS[what](g)


# ---------- Recorder downloads ----------

# The extension folder is copied into the server image (/srv/extension); in a checkout it sits next to server/.
EXTENSION_DIRS = [Path(os.environ["TRAILMARK_EXTENSION_DIR"])] if os.environ.get("TRAILMARK_EXTENSION_DIR") else [
    Path(__file__).resolve().parents[1] / "extension", Path(__file__).resolve().parents[2] / "extension"]
# The Windows app is built on GitHub's Windows runners and attached to every release: TrailmarkSetup.exe (installs
# to %LOCALAPPDATA%\Programs, Start menu, uninstall) and Trailmark.exe (one portable file). Put either in
# <data>/downloads/ to serve it from this server instead (no internet needed). TRAILMARK_WINDOWS_URL points the
# installer link somewhere else.
RELEASES = "https://github.com/Spacegoose02/trailmark/releases/latest/download"
WINDOWS_URLS = {
    "TrailmarkSetup.exe": os.environ.get("TRAILMARK_WINDOWS_URL", "").strip() or f"{RELEASES}/TrailmarkSetup.exe",
    "Trailmark.exe": f"{RELEASES}/Trailmark.exe",
}


def _extension_dir() -> Path | None:
    return next((d for d in EXTENSION_DIRS if (d / "manifest.json").is_file()), None)


def _local_download(name: str) -> Path | None:
    f = db.DATA_DIR / "downloads" / name
    return f if f.is_file() else None


@app.get("/api/downloads", responses=returns(schemas.Downloads))
def downloads(me: dict = Depends(auth)):
    """Where to get the recorders, for the "Get the recorder" page."""
    ext = _extension_dir()
    setup, portable = _local_download("TrailmarkSetup.exe"), _local_download("Trailmark.exe")
    return {
        "server_url": PUBLIC_URL,
        "windows": {"url": "/download/TrailmarkSetup.exe", "from_server": bool(setup),
                    "size": setup.stat().st_size if setup else None,
                    "portable_url": "/download/Trailmark.exe", "portable_from_server": bool(portable)},
        "extension": {"url": "/download/trailmark-extension.zip",
                      "version": json.loads((ext / "manifest.json").read_text()).get("version")} if ext else None,
    }


# Plain links (no sign-in): a browser download can't send the bearer token, and both recorders are open source.
@app.get("/download/TrailmarkSetup.exe")
@app.get("/download/Trailmark.exe")
def download_windows(request: Request):
    name = request.url.path.rsplit("/", 1)[1]
    f = _local_download(name)
    if f:
        return FileResponse(f, media_type="application/vnd.microsoft.portable-executable", filename=name)
    return RedirectResponse(WINDOWS_URLS[name])


@app.get("/download/trailmark-extension.zip")
def download_extension():
    ext = _extension_dir()
    if not ext:
        raise HTTPException(404, "This server was built without the browser extension.")
    version = json.loads((ext / "manifest.json").read_text()).get("version", "")
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        for f in sorted(ext.rglob("*")):
            if f.is_file() and not f.name.startswith("."):
                z.write(f, f"trailmark-extension/{f.relative_to(ext).as_posix()}")
    name = f"trailmark-extension-{version}.zip" if version else "trailmark-extension.zip"
    return Response(buf.getvalue(), media_type="application/zip",
                    headers={"Content-Disposition": f'attachment; filename="{name}"'})


# ---------- AI assistants (MCP) ----------

mcp_endpoint = mcp_server.Endpoint(must_guide=must_guide, make_guide=make_guide, new_guide=NewGuide,
                                   markdown=guide_markdown, site_url=site_url)
app.router.add_route("/mcp", mcp_endpoint, include_in_schema=False)


# ---------- Editor app ----------

@app.get("/")
def root():
    return RedirectResponse("/app/")


@app.get("/healthz")
def healthz():
    return {"ok": True}


app.mount("/app", StaticFiles(directory=STATIC, html=True), name="app")
