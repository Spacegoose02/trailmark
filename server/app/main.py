"""Trailmark server: stores recorded guides, serves the editor and shareable guide pages."""
import asyncio
import base64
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

from fastapi import Depends, FastAPI, File, Form, Header, HTTPException, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, HTMLResponse, RedirectResponse, Response
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

from . import ai, db, images, racky
from .describe import describe
from .render import render_guide, render_markdown

TOKEN = os.environ.get("TRAILMARK_TOKEN", "").strip()
PUBLIC_URL = os.environ.get("TRAILMARK_PUBLIC_URL", "").rstrip("/")
MERGE_WINDOW = 180  # seconds: typing into a field you just clicked becomes one step
STATIC = Path(__file__).parent / "static"

@asynccontextmanager
async def lifespan(_app):
    _startup()
    task = asyncio.create_task(racky.sync_loop(PUBLIC_URL)) if racky.enabled() else None
    yield
    if task:
        task.cancel()


app = FastAPI(title="Trailmark", docs_url="/api/docs", openapi_url="/api/openapi.json", lifespan=lifespan)
# Recorders (extension, Windows app) call the API from other origins; auth is by bearer token.
app.add_middleware(CORSMiddleware, allow_origins=["*"], allow_methods=["*"], allow_headers=["*"])


def _startup():
    global TOKEN
    db.init()
    if not TOKEN:
        # No token configured: create one on first start and keep it in the data folder.
        f = db.DATA_DIR / "token.txt"
        if not f.exists():
            f.write_text(secrets.token_urlsafe(24))
        TOKEN = f.read_text().strip()
        print(f"Trailmark access token (from {f}): {TOKEN}", flush=True)


def auth(authorization: str = Header(default="")):
    got = authorization.removeprefix("Bearer ").strip()
    if not secrets.compare_digest(got, TOKEN):
        raise HTTPException(401, "Missing or wrong access token")


def share_url(g: dict) -> str:
    return f"{PUBLIC_URL}/g/{g['share_id']}"


def with_urls(g: dict) -> dict:
    g = dict(g)
    g["share_url"] = share_url(g)
    g["racky"] = racky.state(g["id"]) if g.get("racky_note_id") or g.get("racky_error") else None
    for k in [k for k in g if k.startswith("racky_")]:
        g.pop(k)
    for s in g.get("steps", []):
        s["image_url"] = f"/g/{g['share_id']}/img/{s['id']}.jpg?v={int(s['created_at'])}" if s["has_shot"] else None
    return g


def must_guide(guide_id: str) -> dict:
    g = db.get_guide(guide_id)
    if not g:
        raise HTTPException(404, "Guide not found")
    return g


# ---------- API ----------

@app.get("/api/ping", dependencies=[Depends(auth)])
def ping():
    return {"ok": True, "app": "trailmark", "ai": ai.info()}


class GuideIn(BaseModel):
    title: str = ""
    start_url: str = ""
    description: str | None = None


@app.get("/api/guides", dependencies=[Depends(auth)])
def list_guides():
    out = []
    for g in db.list_guides():
        g["share_url"] = share_url(g)
        g["racky_published"] = bool(g.get("racky_note_id"))
        g["cover_url"] = f"/g/{g['share_id']}/img/{g['cover_step']}.jpg" if g.get("cover_step") else None
        out.append(g)
    return out


@app.post("/api/guides", dependencies=[Depends(auth)])
def create_guide(body: GuideIn):
    g = db.create_guide(body.title.strip() or time.strftime("Recording %b %d, %H:%M"), body.start_url)
    g["steps"] = []
    return with_urls(g)


@app.get("/api/guides/{guide_id}", dependencies=[Depends(auth)])
def get_guide(guide_id: str):
    return with_urls(must_guide(guide_id))


@app.patch("/api/guides/{guide_id}", dependencies=[Depends(auth)])
def patch_guide(guide_id: str, body: GuideIn):
    must_guide(guide_id)
    db.update_guide(guide_id, {"title": body.title or None, "description": body.description})
    return with_urls(must_guide(guide_id))


@app.delete("/api/guides/{guide_id}", dependencies=[Depends(auth)])
def delete_guide(guide_id: str):
    must_guide(guide_id)
    db.delete_guide(guide_id)
    return {"ok": True}


@app.post("/api/guides/{guide_id}/steps", dependencies=[Depends(auth)])
async def add_step(guide_id: str, event: str = Form(...), screenshot: UploadFile | None = File(default=None)):
    """Recorders post one raw event (+ screenshot). The server writes the step text."""
    must_guide(guide_id)
    try:
        ev = json.loads(event)
    except json.JSONDecodeError:
        raise HTTPException(400, "event must be JSON")
    if ev.get("kind") not in ("click", "type", "select", "key", "navigate"):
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
        images.save_upload(step, raw)
    return {"step": step, "merged": merged}


class Box(BaseModel):
    x: float
    y: float
    w: float
    h: float


class StepPatch(BaseModel):
    text: str | None = None
    tip: str | None = None
    highlight: bool | None = None
    redactions: list[Box] | None = None


def _clamp(b: Box) -> dict:
    x, y = min(max(b.x, 0.0), 1.0), min(max(b.y, 0.0), 1.0)
    return {"x": x, "y": y, "w": min(max(b.w, 0.0), 1.0 - x), "h": min(max(b.h, 0.0), 1.0 - y)}


@app.patch("/api/steps/{step_id}", dependencies=[Depends(auth)])
def patch_step(step_id: str, body: StepPatch):
    if not db.get_step(step_id):
        raise HTTPException(404, "Step not found")
    fields = body.model_dump(exclude={"redactions"})
    if body.redactions is not None:
        fields["redactions"] = [_clamp(b) for b in body.redactions][:50]
    step = db.update_step(step_id, fields)
    if body.redactions is not None:
        images.render(step)
    return with_step_url(step)


def with_step_url(step: dict) -> dict:
    g = db.get_guide(step["guide_id"], with_steps=False)
    step["image_url"] = (f"/g/{g['share_id']}/img/{step['id']}.jpg?v={int(time.time())}"
                         if step["has_shot"] else None)
    return step


@app.put("/api/steps/{step_id}/screenshot", dependencies=[Depends(auth)])
async def replace_screenshot(step_id: str, screenshot: UploadFile = File(...)):
    """Swap in another picture (e.g. a cleaner one). The click highlight and blurred areas are dropped."""
    if not db.get_step(step_id):
        raise HTTPException(404, "Step not found")
    raw = await screenshot.read()
    try:
        from PIL import Image
        img = Image.open(io.BytesIO(raw)).convert("RGB")
    except Exception:
        raise HTTPException(400, "That file isn't an image")
    buf = io.BytesIO()
    img.save(buf, "JPEG", quality=88)
    step = db.update_step(step_id, {"has_shot": True, "redactions": [], "clear_click": True,
                                    "vw": img.width, "vh": img.height})
    images.save_upload(step, buf.getvalue())
    return with_step_url(step)


class ManualStep(BaseModel):
    text: str = "New step"
    after: str | None = None


@app.post("/api/guides/{guide_id}/steps/manual", dependencies=[Depends(auth)])
def add_manual_step(guide_id: str, body: ManualStep):
    """A step you write yourself (no screenshot), optionally right after another step."""
    must_guide(guide_id)
    step = db.add_step(guide_id, {"kind": "note", "text": body.text.strip() or "New step"}, after=body.after)
    return with_step_url(step)


@app.delete("/api/steps/{step_id}", dependencies=[Depends(auth)])
def delete_step(step_id: str):
    db.delete_step(step_id)
    return {"ok": True}


class Order(BaseModel):
    step_ids: list[str]


@app.put("/api/guides/{guide_id}/order", dependencies=[Depends(auth)])
def reorder(guide_id: str, body: Order):
    must_guide(guide_id)
    db.reorder(guide_id, body.step_ids)
    return with_urls(must_guide(guide_id))


class BulkStep(BaseModel):
    id: str
    text: str
    tip: str = ""


class Bulk(BaseModel):
    title: str | None = None
    description: str | None = None
    steps: list[BulkStep] = []


@app.put("/api/guides/{guide_id}/bulk", dependencies=[Depends(auth)])
def bulk(guide_id: str, body: Bulk):
    """Set title/summary and many step texts at once (used to apply or undo AI polish)."""
    must_guide(guide_id)
    db.update_guide(guide_id, {"title": body.title, "description": body.description})
    for s in body.steps:
        db.update_step(s.id, {"text": s.text, "tip": s.tip})
    return with_urls(must_guide(guide_id))


# ---------- AI polish (background job with progress) ----------

JOBS: dict[str, dict] = {}


@app.get("/api/ai", dependencies=[Depends(auth)])
def ai_info():
    return ai.info()


@app.post("/api/guides/{guide_id}/polish", dependencies=[Depends(auth)])
async def polish(guide_id: str):
    g = must_guide(guide_id)
    if ai.PROVIDER == "none":
        raise HTTPException(400, "AI is turned off on this server (TRAILMARK_AI=none)")
    job = {"id": uuid.uuid4().hex, "status": "running", "done": 0, "total": len(g["steps"]) + 1, "error": None,
           "before": {"title": g["title"], "description": g["description"],
                      "steps": [{"id": s["id"], "text": s["text"], "tip": s["tip"]} for s in g["steps"]]}}
    JOBS[job["id"]] = job
    asyncio.create_task(_run_polish(g, job))
    return job


async def _run_polish(g: dict, job: dict):
    try:
        steps = g["steps"]
        new_texts = []
        for i, s in enumerate(steps):
            img = None
            f = images.served_file(s)
            if f:
                img = f.read_bytes()
            res = await ai.polish_step(s, new_texts[-1] if new_texts else "",
                                       steps[i + 1]["text"] if i + 1 < len(steps) else "", img)
            db.update_step(s["id"], res)
            new_texts.append(res["text"])
            job["done"] = i + 1
        if new_texts:
            meta = await ai.title_guide([{"text": t} for t in new_texts])
            db.update_guide(g["id"], {"title": meta["title"] or None, "description": meta["summary"] or None})
        job["done"] = job["total"]
        job["status"] = "done"
    except Exception as e:  # report to the editor rather than crash the task
        job["status"] = "error"
        job["error"] = str(e)


@app.get("/api/jobs/{job_id}", dependencies=[Depends(auth)])
def get_job(job_id: str):
    if job_id not in JOBS:
        raise HTTPException(404, "Job not found")
    return JOBS[job_id]


# ---------- Racky (notes and doc sites) ----------

@app.get("/api/integrations", dependencies=[Depends(auth)])
def integrations():
    return {"racky": racky.info(), "ai": ai.info()}


class PublishIn(BaseModel):
    force: bool = False


@app.post("/api/guides/{guide_id}/racky", dependencies=[Depends(auth)])
async def racky_publish(guide_id: str, body: PublishIn = PublishIn()):
    must_guide(guide_id)
    try:
        return await racky.publish(guide_id, PUBLIC_URL, force=body.force)
    except racky.RackyError as e:
        if str(e) == "edited_in_racky":
            raise HTTPException(409, "This guide's note was edited in Racky since Trailmark last published it.")
        raise HTTPException(502, str(e))


@app.delete("/api/guides/{guide_id}/racky", dependencies=[Depends(auth)])
async def racky_unlink(guide_id: str):
    must_guide(guide_id)
    await racky.unlink(guide_id)
    return {"ok": True}


# ---------- Public guide pages (anyone with the link) ----------

def _public(share_id: str) -> dict:
    g = db.get_guide(share_id=share_id)
    if not g:
        raise HTTPException(404, "Guide not found")
    return g


_img_file = images.served_file


ACTIONS = ('<button onclick="print()">Save as PDF</button>'
           '<a href="{base}/export.html">Download HTML</a><a href="{base}/export.md.zip">Markdown</a>')


@app.get("/g/{share_id}", response_class=HTMLResponse)
def view(share_id: str, print: int = 0):
    g = _public(share_id)
    base = f"/g/{share_id}"
    return render_guide(g, lambda s: f"{base}/img/{s['id']}.jpg?v={int(s['created_at'])}" if _img_file(s) else None,
                        ACTIONS.format(base=base), auto_print=bool(print))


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


@app.get("/g/{share_id}/export.html")
def export_html(share_id: str):
    g = _public(share_id)

    def data_uri(s):
        f = _img_file(s)
        return "data:image/jpeg;base64," + base64.b64encode(f.read_bytes()).decode() if f else None

    page = render_guide(g, data_uri, '<button onclick="print()">Save as PDF</button>')
    return Response(page, media_type="text/html",
                    headers={"Content-Disposition": f'attachment; filename="{_slug(g["title"])}.html"'})


@app.get("/g/{share_id}/export.md.zip")
def export_md(share_id: str):
    g = _public(share_id)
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


# ---------- Editor app ----------

@app.get("/")
def root():
    return RedirectResponse("/app/")


@app.get("/healthz")
def healthz():
    return {"ok": True}


app.mount("/app", StaticFiles(directory=STATIC, html=True), name="app")
