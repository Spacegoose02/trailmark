"""API tests. Run from server/: pip install -r requirements.txt -r requirements-dev.txt && pytest"""
import importlib
import io
import json
import sqlite3
import zipfile

import httpx
import pytest
from fastapi.testclient import TestClient
from PIL import Image

TOKEN = "test-token"
H = {"Authorization": f"Bearer {TOKEN}"}


@pytest.fixture()
def app_env(tmp_path, monkeypatch):
    monkeypatch.setenv("TRAILMARK_DATA", str(tmp_path))
    monkeypatch.setenv("TRAILMARK_TOKEN", TOKEN)
    monkeypatch.setenv("TRAILMARK_PUBLIC_URL", "http://guides.test")
    monkeypatch.setenv("RACKY_URL", "http://racky.test")
    monkeypatch.setenv("RACKY_TOKEN", "rk_test")
    monkeypatch.setenv("RACKY_AUTO_SYNC", "false")
    from app import accounts, ai, db, racky, main
    for m in (db, accounts, ai, racky, main):
        importlib.reload(m)
    return main, db, ai, racky


@pytest.fixture()
def client(app_env):
    main = app_env[0]
    with TestClient(main.app) as c:
        yield c


def jpeg(w=1600, h=1000):
    b = io.BytesIO()
    Image.new("RGB", (w, h), (240, 240, 250)).save(b, "JPEG")
    return b.getvalue()


def add(client, gid, ev, shot=True):
    files = {"screenshot": ("s.jpg", jpeg(), "image/jpeg")} if shot else None
    r = client.post(f"/api/guides/{gid}/steps", data={"event": json.dumps(ev)}, files=files, headers=H)
    assert r.status_code == 200, r.text
    return r.json()


FIELD = {"label": "Email", "role": "field", "selector": "#email", "rect": {"x": 100, "y": 100, "w": 300, "h": 40}}


def new_guide(client, title="Test guide"):
    return client.post("/api/guides", json={"title": title}, headers=H).json()


def test_auth_required(client):
    assert client.get("/api/guides").status_code == 401
    assert client.get("/api/guides", headers={"Authorization": "Bearer wrong"}).status_code == 401
    assert client.get("/api/guides", headers=H).status_code == 200


def test_auto_token_when_unset(tmp_path, monkeypatch):
    monkeypatch.setenv("TRAILMARK_DATA", str(tmp_path))
    monkeypatch.delenv("TRAILMARK_TOKEN", raising=False)
    from app import accounts, db, main
    importlib.reload(db)
    importlib.reload(accounts)
    importlib.reload(main)
    with TestClient(main.app) as c:
        token = (tmp_path / "token.txt").read_text().strip()
        assert len(token) > 20
        assert c.get("/api/ping", headers={"Authorization": f"Bearer {token}"}).status_code == 200
        assert c.get("/api/ping").status_code == 401


def test_record_merge_and_text(client):
    g = new_guide(client)
    add(client, g["id"], {"kind": "navigate", "page_title": "Billing", "url": "https://x"})
    add(client, g["id"], {"kind": "click", "target": FIELD, "click_x": 200, "click_y": 120, "vw": 800, "vh": 500})
    r = add(client, g["id"], {"kind": "type", "value": "a@b.co", "target": FIELD, "vw": 800, "vh": 500})
    assert r["merged"] is True
    # Date pickers send several changes for one field: still one step, keeping the last value.
    r = add(client, g["id"], {"kind": "type", "value": "a@b.com", "target": FIELD, "vw": 800, "vh": 500})
    assert r["merged"] is True
    add(client, g["id"], {"kind": "click", "target": {"label": "Save", "role": "button", "selector": "#save",
                                                      "rect": {"x": 500, "y": 400, "w": 80, "h": 30}},
                          "click_x": 540, "click_y": 415, "vw": 800, "vh": 500})
    steps = client.get(f"/api/guides/{g['id']}", headers=H).json()["steps"]
    assert [s["text"] for s in steps] == ["Go to **Billing**", "Type `a@b.com` into **Email**", "Click **Save**"]
    assert steps[1]["click_x"] == 200  # kept from the click
    assert all(s["image_url"] for s in steps)


def test_shortcut_right_click_drag_and_scroll_steps(client, app_env):
    db = app_env[1]
    g = new_guide(client)
    card = {"label": "Fix login bug", "role": "button", "selector": "#c1", "rect": {"x": 50, "y": 100, "w": 200, "h": 60}}
    add(client, g["id"], {"kind": "key", "value": "Ctrl+S", "target": {}})
    add(client, g["id"], {"kind": "click", "target": {**card, "button": "right"}, "click_x": 60, "click_y": 110, "vw": 800, "vh": 500})
    s = add(client, g["id"], {"kind": "drag", "click_x": 60, "click_y": 110, "vw": 800, "vh": 500,
                              "target": {**card, "drop": {"label": "Done", "x": 600, "y": 300}}})["step"]
    add(client, g["id"], {"kind": "scroll", "value": "down", "anchor": "Billing history", "target": {}})
    add(client, g["id"], {"kind": "scroll", "value": "up", "target": {"label": "Comments"}}, shot=False)
    steps = client.get(f"/api/guides/{g['id']}", headers=H).json()["steps"]
    assert [x["text"] for x in steps] == ["Press **Ctrl+S**", "Right-click **Fix login bug**",
                                          "Drag **Fix login bug** onto **Done**", "Scroll down to **Billing history**",
                                          "Scroll up in **Comments**"]
    assert db.shot_path(s["id"], True).exists()  # drag arrow drawn
    bad = client.post(f"/api/guides/{g['id']}/steps", data={"event": json.dumps({"kind": "hover"})}, headers=H)
    assert bad.status_code == 400


def test_password_never_in_text(client):
    g = new_guide(client)
    t = {**FIELD, "label": "Password", "selector": "#pw", "field_type": "password"}
    add(client, g["id"], {"kind": "type", "value": "hunter2", "target": t})
    step = client.get(f"/api/guides/{g['id']}", headers=H).json()["steps"][0]
    assert "hunter2" not in step["text"]
    assert step["text"] == "Enter your password in **Password**"


def test_edit_reorder_delete(client):
    g = new_guide(client)
    a = add(client, g["id"], {"kind": "key", "value": "Enter"}, shot=False)["step"]
    b = add(client, g["id"], {"kind": "key", "value": "Tab"}, shot=False)["step"]
    client.patch(f"/api/steps/{a['id']}", json={"text": "Press **Enter** to search", "tip": "Or click the icon"}, headers=H)
    r = client.put(f"/api/guides/{g['id']}/order", json={"step_ids": [b["id"], a["id"]]}, headers=H).json()
    assert [s["id"] for s in r["steps"]] == [b["id"], a["id"]]
    assert r["steps"][1]["tip"] == "Or click the icon"
    client.delete(f"/api/steps/{b['id']}", headers=H)
    assert len(client.get(f"/api/guides/{g['id']}", headers=H).json()["steps"]) == 1


def test_public_page_and_exports(client):
    g = new_guide(client, "Make a <b>report</b>")
    add(client, g["id"], {"kind": "click", "target": FIELD, "click_x": 200, "click_y": 120, "vw": 800, "vh": 500})
    full = client.get(f"/api/guides/{g['id']}", headers=H).json()
    assert full["share_url"].startswith("http://guides.test/g/")
    path = "/g/" + full["share_url"].rsplit("/", 1)[1]
    page = client.get(path)
    assert page.status_code == 200 and "&lt;b&gt;report" in page.text  # escaped
    img = client.get(full["steps"][0]["image_url"])
    assert img.status_code == 200 and img.headers["content-type"] == "image/jpeg"
    html = client.get(f"{path}/export.html")
    assert "data:image/jpeg;base64," in html.text
    z = zipfile.ZipFile(io.BytesIO(client.get(f"{path}/export.md.zip").content))
    assert "README.md" in z.namelist() and "images/step-01.jpg" in z.namelist()
    assert client.get("/g/not-a-real-id").status_code == 404


def test_highlight_toggle(client, app_env):
    db = app_env[1]
    g = new_guide(client)
    s = add(client, g["id"], {"kind": "click", "target": FIELD, "click_x": 200, "click_y": 120, "vw": 800, "vh": 500})["step"]
    assert db.shot_path(s["id"], True).exists()
    r = client.patch(f"/api/steps/{s['id']}", json={"highlight": False}, headers=H).json()
    assert r["highlight"] is False


def test_ai_polish_and_undo(client, app_env, monkeypatch):
    ai = app_env[2]

    async def fake_chat(system, user, images=None):
        if "title" in system and "summary" in system:
            return '{"title": "Save your email", "summary": "Shows how."}'
        draft = user.split("DRAFT: ")[1]
        return json.dumps({"text": "Polished " + draft, "tip": ""})

    monkeypatch.setattr(ai, "chat", fake_chat)
    monkeypatch.setattr(ai, "PROVIDER", "ollama")
    g = new_guide(client)
    add(client, g["id"], {"kind": "click", "target": FIELD, "click_x": 1, "click_y": 1, "vw": 800, "vh": 500})
    job = client.post(f"/api/guides/{g['id']}/polish", headers=H).json()
    for _ in range(50):
        job = client.get(f"/api/jobs/{job['id']}", headers=H).json()
        if job["status"] != "running":
            break
    assert job["status"] == "done", job
    after = client.get(f"/api/guides/{g['id']}", headers=H).json()
    assert after["title"] == "Save your email"
    assert after["steps"][0]["text"].startswith("Polished ")
    client.put(f"/api/guides/{g['id']}/bulk", json=job["before"], headers=H)
    undone = client.get(f"/api/guides/{g['id']}", headers=H).json()
    assert undone["title"] == "Test guide" and undone["steps"][0]["text"] == "Click the **Email** field"


def test_migration_from_first_release(tmp_path, monkeypatch):
    """A database made by the first release (no Racky columns) still accepts new guides after upgrading."""
    con = sqlite3.connect(tmp_path / "trailmark.db")
    con.executescript("""CREATE TABLE guides (id TEXT PRIMARY KEY, share_id TEXT UNIQUE NOT NULL, title TEXT NOT NULL,
        description TEXT NOT NULL DEFAULT '', start_url TEXT NOT NULL DEFAULT '', created_at REAL NOT NULL,
        updated_at REAL NOT NULL);
        INSERT INTO guides VALUES ('old', 'sh', 'Old guide', '', '', 1, 1);""")
    con.close()
    monkeypatch.setenv("TRAILMARK_DATA", str(tmp_path))
    from app import accounts, db
    importlib.reload(db)
    db.init()
    db.init()  # running again is a no-op
    accounts.init()
    assert db.get_guide("old")["racky_note_id"] is None
    assert db.create_guide("New")["title"] == "New"


# ---------------- Racky ----------------

class FakeRacky:
    """Just enough of Racky's API (docs/API.md) to exercise publishing."""

    def __init__(self):
        self.notebooks, self.notes, self.atts, self.deleted = {}, {}, {}, []
        self.n = 0

    def _id(self):
        self.n += 1
        return f"id{self.n}"

    def handler(self, req: httpx.Request) -> httpx.Response:
        assert req.headers["Authorization"] == "Bearer rk_test"
        p, m = req.url.path, req.method
        if m == "GET" and p.startswith("/api/notebooks/"):
            nb = self.notebooks.get(p.rsplit("/", 1)[1])
            return httpx.Response(200, json=nb) if nb else httpx.Response(404, json={"error": "not_found"})
        if m == "POST" and p == "/api/notebooks":
            body = json.loads(req.content)
            nb = {"id": self._id(), **body}
            self.notebooks[body["slug"]] = nb
            return httpx.Response(201, json=nb)
        if m == "POST" and p == "/api/notes":
            body = json.loads(req.content)
            note = {"id": self._id(), "version": 1, "deletedAt": None, **body}
            self.notes[note["id"]] = note
            return httpx.Response(201, json=note)
        if p.startswith("/api/notes/") and p.endswith("/attachments") and m == "POST":
            att = {"id": self._id(), "filename": req.url.params["filename"], "size": len(req.content)}
            self.atts[att["id"]] = att
            return httpx.Response(201, json=att)
        if p.startswith("/api/notes/"):
            nid = p.split("/")[3]
            note = self.notes.get(nid)
            if not note:
                return httpx.Response(404, json={"error": "not_found"})
            if m == "GET":
                return httpx.Response(200, json=note)
            if m == "PATCH":
                note.update(json.loads(req.content))
                note["version"] += 1
                return httpx.Response(200, json={"note": note, "conflict": False})
        if m == "DELETE" and p.startswith("/api/attachments/"):
            self.deleted.append(p.rsplit("/", 1)[1])
            return httpx.Response(204)
        return httpx.Response(500, json={"error": f"unexpected {m} {p}"})


@pytest.fixture()
def fake_racky(app_env, monkeypatch):
    racky = app_env[3]
    fake = FakeRacky()

    def client():
        return httpx.AsyncClient(base_url="http://racky.test/api", transport=httpx.MockTransport(fake.handler),
                                 headers={"Authorization": "Bearer rk_test"})

    monkeypatch.setattr(racky, "_client", client)
    return fake


def test_racky_publish_update_and_conflict(client, fake_racky):
    assert client.get("/api/integrations", headers=H).json()["racky"]["enabled"] is True
    g = new_guide(client, "Request time off")
    a = add(client, g["id"], {"kind": "click", "target": FIELD, "click_x": 2, "click_y": 2, "vw": 800, "vh": 500})["step"]
    add(client, g["id"], {"kind": "click", "target": {**FIELD, "selector": "#b", "label": "Send"},
                          "click_x": 3, "click_y": 3, "vw": 800, "vh": 500})

    st = client.post(f"/api/guides/{g['id']}/racky", json={}, headers=H).json()
    assert st["note_id"] and st["url"] == f"http://racky.test/n/{st['note_id']}" and st["error"] is None
    note = fake_racky.notes[st["note_id"]]
    assert note["kind"] == "guide" and note["title"] == "Request time off"
    assert "1. Click the **Email** field" in note["content"] and note["content"].count("/api/attachments/") == 2
    assert "http://guides.test/app/#/guide/" in note["content"]
    assert fake_racky.notebooks["guides"]["title"] == "Guides"
    assert len(fake_racky.atts) == 2

    # Text edits re-publish without uploading screenshots again.
    client.patch(f"/api/steps/{a['id']}", json={"text": "Click **Email**"}, headers=H)
    assert client.get(f"/api/guides/{g['id']}", headers=H).json()["racky"]["pending"] is True
    client.post(f"/api/guides/{g['id']}/racky", json={}, headers=H)
    assert "1. Click **Email**" in note["content"] and len(fake_racky.atts) == 2
    # A changed screenshot replaces just that attachment.
    client.patch(f"/api/steps/{a['id']}", json={"highlight": False}, headers=H)
    client.post(f"/api/guides/{g['id']}/racky", json={}, headers=H)
    assert len(fake_racky.atts) == 3 and len(fake_racky.deleted) == 1

    # Someone edits the note in Racky: Trailmark refuses to overwrite unless forced.
    note["version"] += 5
    r = client.post(f"/api/guides/{g['id']}/racky", json={}, headers=H)
    assert r.status_code == 409
    assert client.post(f"/api/guides/{g['id']}/racky", json={"force": True}, headers=H).status_code == 200

    # Unlink keeps the note but stops syncing.
    client.delete(f"/api/guides/{g['id']}/racky", headers=H)
    assert client.get(f"/api/guides/{g['id']}", headers=H).json()["racky"] is None
    assert st["note_id"] in fake_racky.notes


def test_racky_note_deleted_in_racky_is_recreated(client, fake_racky):
    g = new_guide(client)
    add(client, g["id"], {"kind": "key", "value": "Enter"}, shot=False)
    first = client.post(f"/api/guides/{g['id']}/racky", json={}, headers=H).json()["note_id"]
    del fake_racky.notes[first]
    second = client.post(f"/api/guides/{g['id']}/racky", json={}, headers=H).json()["note_id"]
    assert second != first and second in fake_racky.notes


def test_racky_sync_queue(client, app_env, fake_racky, monkeypatch):
    db = app_env[1]
    g = new_guide(client)
    s = add(client, g["id"], {"kind": "key", "value": "Enter"}, shot=False)["step"]
    client.post(f"/api/guides/{g['id']}/racky", json={}, headers=H)
    assert db.guides_needing_sync(0) == []
    client.patch(f"/api/steps/{s['id']}", json={"text": "Press **Enter**"}, headers=H)
    assert db.guides_needing_sync(-60) == [g["id"]]   # edited, and quiet long enough
    assert db.guides_needing_sync(3600) == []         # still being edited


# ---------------- Blur, replace, manual steps ----------------

def noisy_jpeg(w=800, h=500):
    import random
    img = Image.new("RGB", (w, h))
    img.putdata([(random.randrange(256), random.randrange(256), random.randrange(256)) for _ in range(w * h)])
    b = io.BytesIO()
    img.save(b, "JPEG", quality=95)
    return b.getvalue()


def test_blur_area_is_applied_everywhere(client, app_env):
    db = app_env[1]
    from app import images
    g = new_guide(client)
    r = client.post(f"/api/guides/{g['id']}/steps", headers=H,
                    data={"event": json.dumps({"kind": "click", "target": FIELD, "click_x": 700, "click_y": 450,
                                               "vw": 800, "vh": 500})},
                    files={"screenshot": ("s.jpg", noisy_jpeg(), "image/jpeg")})
    step = r.json()["step"]
    box = {"x": 0.0, "y": 0.0, "w": 0.5, "h": 0.5}
    out = client.patch(f"/api/steps/{step['id']}", json={"redactions": [box]}, headers=H).json()
    assert out["redactions"] == [box]
    step = db.get_step(step["id"])

    def spread(path, region):
        im = Image.open(path).convert("L").crop(region)
        lo, hi = im.getextrema()
        return sum(abs(a - b) for a, b in zip(im.getdata(), list(im.getdata())[1:])) / (im.width * im.height)

    blurred = (40, 40, 360, 210)   # inside the box, away from the highlight
    assert spread(db.shot_path(step["id"]), blurred) > 40          # original is noisy
    for highlight in (True, False):
        client.patch(f"/api/steps/{step['id']}", json={"highlight": highlight}, headers=H)
        f = images.served_file(db.get_step(step["id"]))
        assert f != db.shot_path(step["id"])
        assert spread(f, blurred) < 10                            # served copy is smoothed

    # If the derived file is missing, the original is never served instead.
    for p in (images.redacted_path(step["id"]), db.shot_path(step["id"], True)):
        p.unlink()
    assert images.served_file(db.get_step(step["id"])) is None

    client.patch(f"/api/steps/{step['id']}", json={"redactions": []}, headers=H)
    assert not images.redacted_path(step["id"]).exists()


def test_replace_screenshot_and_manual_steps(client, app_env):
    db = app_env[1]
    g = new_guide(client)
    a = add(client, g["id"], {"kind": "click", "target": FIELD, "click_x": 200, "click_y": 120, "vw": 800, "vh": 500})["step"]
    c = add(client, g["id"], {"kind": "key", "value": "Enter"}, shot=False)["step"]
    png = io.BytesIO()
    Image.new("RGB", (300, 200), "red").save(png, "PNG")
    r = client.put(f"/api/steps/{c['id']}/screenshot", files={"screenshot": ("x.png", png.getvalue(), "image/png")}, headers=H)
    assert r.status_code == 200 and r.json()["has_shot"] and r.json()["click_x"] is None
    assert Image.open(db.shot_path(c["id"])).size == (300, 200)
    bad = client.put(f"/api/steps/{c['id']}/screenshot", files={"screenshot": ("x.txt", b"nope", "text/plain")}, headers=H)
    assert bad.status_code == 400

    m = client.post(f"/api/guides/{g['id']}/steps/manual", json={"text": "Wait for the green tick", "after": a["id"]}, headers=H).json()
    end = client.post(f"/api/guides/{g['id']}/steps/manual", json={}, headers=H).json()
    steps = client.get(f"/api/guides/{g['id']}", headers=H).json()["steps"]
    assert [s["id"] for s in steps] == [a["id"], m["id"], c["id"], end["id"]]
    assert steps[1]["text"] == "Wait for the green tick" and steps[1]["image_url"] is None


def test_downloads(client, app_env, tmp_path):
    main = app_env[0]
    assert client.get("/api/downloads").status_code == 401
    d = client.get("/api/downloads", headers=H).json()
    assert d["server_url"] == "http://guides.test"
    assert d["extension"]["version"] == json.loads((main._extension_dir() / "manifest.json").read_text())["version"]

    # The extension zip unpacks to one folder that Chrome can load.
    r = client.get(d["extension"]["url"])
    assert r.status_code == 200 and r.headers["content-type"] == "application/zip"
    assert f'trailmark-extension-{d["extension"]["version"]}.zip' in r.headers["content-disposition"]
    names = zipfile.ZipFile(io.BytesIO(r.content)).namelist()
    assert "trailmark-extension/manifest.json" in names and "trailmark-extension/icons/icon128.png" in names
    assert all(n.startswith("trailmark-extension/") for n in names)

    # Windows app: the installer and the portable exe from the latest GitHub release, unless the server has a copy.
    assert d["windows"]["url"] == "/download/TrailmarkSetup.exe" and d["windows"]["from_server"] is False
    for name in ("TrailmarkSetup.exe", "Trailmark.exe"):
        r = client.get(f"/download/{name}", follow_redirects=False)
        assert r.status_code == 307 and r.headers["location"].endswith(f"/releases/latest/download/{name}")
    (tmp_path / "downloads").mkdir()
    (tmp_path / "downloads" / "TrailmarkSetup.exe").write_bytes(b"MZ fake setup")
    w = client.get("/api/downloads", headers=H).json()["windows"]
    assert w["from_server"] is True and w["size"] == 13 and w["portable_from_server"] is False
    r = client.get("/download/TrailmarkSetup.exe")
    assert r.status_code == 200 and r.content == b"MZ fake setup"
    assert client.get("/download/Trailmark.exe", follow_redirects=False).status_code == 307


def test_downloads_without_extension(client, app_env, monkeypatch, tmp_path):
    monkeypatch.setattr(app_env[0], "EXTENSION_DIRS", [tmp_path / "nope"])
    assert client.get("/api/downloads", headers=H).json()["extension"] is None
    assert client.get("/download/trailmark-extension.zip").status_code == 404
