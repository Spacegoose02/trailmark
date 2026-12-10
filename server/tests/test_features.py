"""Search, drawing and crop, finding private info, embeds, views, history, Word export, comments,
translation, folders, Pages and the Guide me data."""
import asyncio
import importlib
import io
import json
import zipfile

import pytest
from fastapi.testclient import TestClient
from PIL import Image, ImageDraw, ImageFont

from test_accounts import KEY, hdr, invite_and_join, setup_admin

H = hdr(KEY)


@pytest.fixture()
def env(tmp_path, monkeypatch):
    monkeypatch.setenv("TRAILMARK_DATA", str(tmp_path))
    monkeypatch.setenv("TRAILMARK_TOKEN", KEY)
    monkeypatch.setenv("TRAILMARK_PUBLIC_URL", "http://guides.test")
    monkeypatch.delenv("RACKY_URL", raising=False)
    from app import accounts, ai, db, history, main, privacy, racky
    for m in (db, accounts, ai, racky, privacy, history, main):
        importlib.reload(m)
    with TestClient(main.app) as c:
        yield c, main, db


def jpeg(w=1200, h=800, color=(240, 240, 250), text_lines=()):
    img = Image.new("RGB", (w, h), color)
    if text_lines:
        d = ImageDraw.Draw(img)
        try:
            font = ImageFont.truetype("DejaVuSans.ttf", 30)
        except OSError:
            font = ImageFont.truetype("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf", 30)
        for i, line in enumerate(text_lines):
            d.text((60, 80 + i * 90), line, font=font, fill=(20, 20, 20))
    b = io.BytesIO()
    img.save(b, "JPEG", quality=95)
    return b.getvalue()


def guide(c, title="Guide", headers=H, **extra):
    return c.post("/api/guides", json={"title": title, **extra}, headers=headers).json()


def step(c, gid, text="Click **Save**", shot=None, headers=H, target=None):
    ev = {"kind": "click", "text": text, "click_x": 100, "click_y": 100, "vw": 1200, "vh": 800,
          "target": target or {"label": "Save", "role": "button", "selector": "#save", "rect": {"x": 80, "y": 80, "w": 60, "h": 30}},
          "url": "https://app.test/page"}
    files = {"screenshot": ("s.jpg", shot or jpeg(), "image/jpeg")}
    r = c.post(f"/api/guides/{gid}/steps", data={"event": json.dumps(ev)}, files=files, headers=headers)
    assert r.status_code == 200, r.text
    return r.json()["step"]


def served(c, g, s):
    r = c.get(f"/g/{g['share_id']}/img/{s['id']}.jpg")
    assert r.status_code == 200
    return Image.open(io.BytesIO(r.content))


# ---------- Search ----------

def test_search_titles_steps_and_tips(env):
    c = env[0]
    a = guide(c, "Reset a VPN token")
    step(c, a["id"], "Open **Okta admin**")
    b = guide(c, "Order a laptop")
    s = step(c, b["id"], "Click **Submit request**")
    c.patch(f"/api/steps/{s['id']}", json={"tip": "Approval comes from Finance"}, headers=H)
    find = lambda q: [g["title"] for g in c.get("/api/guides", params={"q": q}, headers=H).json()]  # noqa: E731
    assert find("vpn") == ["Reset a VPN token"]
    assert find("okta") == ["Reset a VPN token"]                 # step text
    assert find("finance") == ["Order a laptop"]                 # tip
    assert find("submit laptop") == ["Order a laptop"]           # every word, anywhere in the guide
    assert find("submit vpn") == []
    assert find("100%") == []                                    # LIKE wildcards are escaped
    hit = c.get("/api/guides", params={"q": "okta"}, headers=H).json()[0]
    assert hit["match_text"] == "Open **Okta admin**"


def test_search_never_shows_someone_elses_private_guide(env):
    c = env[0]
    alex = setup_admin(c)
    sam = invite_and_join(c, alex, "sam")
    g = guide(c, "Secret payroll steps", headers=hdr(alex))
    assert g["library"] == "private"
    assert c.get("/api/guides", params={"q": "payroll"}, headers=hdr(sam)).json() == []
    assert len(c.get("/api/guides", params={"q": "payroll"}, headers=hdr(alex)).json()) == 1


# ---------- Drawing and crop ----------

def test_arrows_boxes_text_and_crop(env):
    c = env[0]
    g = guide(c)
    s = step(c, g["id"], shot=jpeg(color=(255, 255, 255)))
    c.patch(f"/api/steps/{s['id']}", json={"highlight": False}, headers=H)
    r = c.patch(f"/api/steps/{s['id']}", json={"annotations": [
        {"type": "box", "x": 0.5, "y": 0.5, "w": 0.2, "h": 0.2, "color": "blue"},
        {"type": "arrow", "x1": 0.1, "y1": 0.9, "x2": 0.4, "y2": 0.6},
        {"type": "text", "x": 0.6, "y": 0.1, "text": "Not this one", "color": "red"},
        {"type": "text", "x": 0.1, "y": 0.1, "text": "  "},           # empty labels are dropped
        {"type": "nonsense"}]}, headers=H)
    assert r.status_code == 200
    assert [a["type"] for a in r.json()["annotations"]] == ["box", "arrow", "text"]
    img = served(c, g, s)
    assert img.size == (1200, 800)
    px = img.getpixel((int(0.5 * 1200) + 1, int(0.6 * 800)))       # left edge of the blue box
    assert px[2] > 150 and px[0] < 120
    # Crop keeps the drawn shapes in place relative to the picture.
    r = c.patch(f"/api/steps/{s['id']}", json={"crop": {"x": 0.5, "y": 0.5, "w": 0.5, "h": 0.5}}, headers=H)
    assert r.json()["crop"] == {"x": 0.5, "y": 0.5, "w": 0.5, "h": 0.5}
    img = served(c, g, s)
    assert img.size == (600, 400)
    px = img.getpixel((1, int(0.1 * 800)))                          # the box edge, now at the crop's left side
    assert px[2] > 150 and px[0] < 120
    # Also with the click highlight on, and in exports.
    c.patch(f"/api/steps/{s['id']}", json={"highlight": True}, headers=H)
    assert served(c, g, s).size == (600, 400)
    r = c.patch(f"/api/steps/{s['id']}", json={"clear_crop": True}, headers=H)
    assert r.json()["crop"] is None and served(c, g, s).size == (1200, 800)


def test_crop_never_reveals_blurred_areas(env):
    c, main, db = env
    g = guide(c)
    s = step(c, g["id"])
    c.patch(f"/api/steps/{s['id']}", json={"redactions": [{"x": 0, "y": 0, "w": 0.5, "h": 0.5}],
                                            "crop": {"x": 0, "y": 0, "w": 0.6, "h": 0.6}}, headers=H)
    f = main.images.served_file(db.get_step(s["id"]))
    assert f.name.endswith((".a.jpg", ".r.jpg"))


def test_replacing_a_picture_clears_drawings_and_crop(env):
    c = env[0]
    g = guide(c)
    s = step(c, g["id"])
    c.patch(f"/api/steps/{s['id']}", json={"annotations": [{"type": "box", "x": .1, "y": .1, "w": .1, "h": .1}],
                                            "crop": {"x": 0, "y": 0, "w": .5, "h": .5}}, headers=H)
    r = c.put(f"/api/steps/{s['id']}/screenshot", files={"screenshot": ("n.jpg", jpeg(), "image/jpeg")}, headers=H)
    assert r.json()["annotations"] == [] and r.json()["crop"] is None


# ---------- Finding private information ----------

needs_ocr = pytest.mark.skipif(not __import__("shutil").which("tesseract"), reason="tesseract not installed")


@needs_ocr
def test_find_private_info_suggests_boxes(env):
    c = env[0]
    alex = setup_admin(c)
    invite_and_join(c, alex, "sam")
    c.patch("/api/admin/users/" + [u for u in c.get("/api/admin/users", headers=hdr(alex)).json()
                                   if u["username"] == "sam"][0]["id"],
            json={"display_name": "Sam Rivera"}, headers=hdr(alex))
    g = guide(c, headers=hdr(alex))
    shot = jpeg(text_lines=["Requester: jane.doe@example.com", "Account 48213377 Status Open",
                            "Assigned to Sam Rivera", "Nothing private here"])
    s = step(c, g["id"], shot=shot, headers=hdr(alex))
    r = c.post(f"/api/guides/{g['id']}/redact/suggest", headers=hdr(alex))
    assert r.status_code == 200, r.text
    boxes = r.json()["steps"][0]["boxes"]
    texts = " | ".join(b["text"] for b in boxes)
    assert "jane.doe@example.com" in texts
    assert "48213377" in texts
    assert "Sam Rivera" in texts
    assert "Nothing" not in texts
    email = next(b for b in boxes if "@" in b["text"])
    assert 0.05 < email["y"] < 0.15 and email["x"] > 0.1           # second word on the first line
    # Accepting them is an ordinary blur; asking again finds nothing new.
    c.patch(f"/api/steps/{s['id']}", json={"redactions": [{k: b[k] for k in "xywh"} for b in boxes]}, headers=hdr(alex))
    assert c.post(f"/api/guides/{g['id']}/redact/suggest", headers=hdr(alex)).json()["total"] == 0


@needs_ocr
def test_auto_redaction_blurs_on_upload(env, monkeypatch):
    c, main, db = env
    monkeypatch.setattr(main.privacy, "AUTO", True)
    g = guide(c)
    s = step(c, g["id"], shot=jpeg(text_lines=["Contact: it-help@example.org"]))
    assert len(db.get_step(s["id"])["redactions"]) == 1
    assert c.get("/api/privacy", headers=H).json() == {"ocr": True, "auto": True}


def test_find_private_info_without_tesseract(env, monkeypatch):
    c, main, _ = env
    monkeypatch.setattr(main.privacy, "TESSERACT", None)
    g = guide(c)
    assert c.post(f"/api/guides/{g['id']}/redact/suggest", headers=H).status_code == 400


def test_typed_values_are_terms():
    from app import privacy
    assert set(privacy.typed_values([{"text": "Type `jdoe@corp.test` into **Email**"}, {"text": "Type `ab` into **X**"}])) \
        == {"jdoe@corp.test"}


# ---------- Embed and views ----------

def test_embed_and_view_counts(env):
    c = env[0]
    g = guide(c, "Embed me")
    step(c, g["id"])
    full = c.get(g["share_url"].replace("http://guides.test", ""))
    assert "Save as PDF" in full.text and "Word" in full.text and "tm-guide-me" in full.text
    emb = c.get(f"/g/{g['share_id']}?embed=1")
    assert emb.status_code == 200
    assert "Open full guide" in emb.text and "Save as PDF" not in emb.text and "trailmark:height" in emb.text
    assert "X-Frame-Options" not in emb.headers
    stats = c.get(f"/api/guides/{g['id']}/stats", headers=H).json()
    assert stats["total"] == 2 and stats["last_30_days"] == 2 and len(stats["days"]) == 30
    assert c.get("/api/guides", headers=H).json()[0]["views"] == 2
    got = c.get(f"/api/guides/{g['id']}", headers=H).json()
    assert got["embed_url"] == f"http://guides.test/g/{g['share_id']}?embed=1"


# ---------- Version history ----------

def test_history_restores_text_order_and_deleted_steps(env, monkeypatch):
    c, main, db = env
    g = guide(c, "Original title")
    s1 = step(c, g["id"], "First")
    s2 = step(c, g["id"], "Second")
    c.patch(f"/api/steps/{s1['id']}", json={"text": "First, edited"}, headers=H)   # snapshot before this edit
    c.delete(f"/api/steps/{s2['id']}", headers=H)                                    # always snapshotted
    c.patch(f"/api/guides/{g['id']}", json={"title": "New title"}, headers=H)
    versions = c.get(f"/api/guides/{g['id']}/versions", headers=H).json()
    assert len(versions) == 2
    first = versions[-1]
    assert first["steps"] == ["First", "Second"] and first["title"] == "Original title"
    assert versions[0]["reason"] == "Before deleting a step"
    r = c.post(f"/api/guides/{g['id']}/versions/{first['id']}/restore", headers=H)
    assert r.status_code == 200
    back = r.json()
    assert [s["text"] for s in back["steps"]] == ["First", "Second"] and back["title"] == "Original title"
    assert c.get(f"/g/{g['share_id']}/img/{s2['id']}.jpg").status_code == 200        # picture came back
    # Restoring saved the state before it, so that can be undone too.
    versions = c.get(f"/api/guides/{g['id']}/versions", headers=H).json()
    assert versions[0]["reason"] == "Before restoring an older version"
    assert versions[0]["steps"] == ["First, edited"]
    # Deleting the guide cleans up the kept pictures.
    c.delete(f"/api/guides/{g['id']}", headers=H)
    assert not any((db.SHOTS_DIR / "trash").iterdir())


def test_history_is_private_like_the_guide(env):
    c = env[0]
    alex = setup_admin(c)
    sam = invite_and_join(c, alex, "sam")
    g = guide(c, headers=hdr(alex))
    assert c.get(f"/api/guides/{g['id']}/versions", headers=hdr(sam)).status_code == 404
    assert c.get(f"/api/guides/{g['id']}/stats", headers=hdr(sam)).status_code == 404


# ---------- Word export ----------

def test_word_export(env):
    c = env[0]
    g = guide(c, "Word guide")
    s = step(c, g["id"], "Click **Save** and type `hello`")
    c.patch(f"/api/steps/{s['id']}", json={"tip": "It saves on its own too"}, headers=H)
    r = c.get(f"/g/{g['share_id']}/export.docx")
    assert r.status_code == 200
    assert r.headers["content-disposition"] == 'attachment; filename="word-guide.docx"'
    z = zipfile.ZipFile(io.BytesIO(r.content))
    xml = z.read("word/document.xml").decode()
    assert "Word guide" in xml and "Save" in xml and "hello" in xml and "It saves on its own too" in xml
    assert "**" not in xml
    assert any(n.startswith("word/media/") for n in z.namelist())


# ---------- Comments ----------

def test_comments(env):
    c = env[0]
    alex = setup_admin(c)
    sam = invite_and_join(c, alex, "sam")
    g = guide(c, headers=hdr(alex), library="shared")
    s = step(c, g["id"], headers=hdr(alex))
    r = c.post(f"/api/guides/{g['id']}/comments", json={"body": "Is this the new menu?", "step_id": s["id"]},
               headers=hdr(sam))
    assert r.status_code == 200
    cm = r.json()
    assert cm["author"] == "sam" and cm["step_id"] == s["id"]
    assert c.post(f"/api/guides/{g['id']}/comments", json={"body": "  "}, headers=hdr(sam)).status_code == 400
    assert c.post(f"/api/guides/{g['id']}/comments", json={"body": "x", "step_id": "nope"}, headers=hdr(sam)).status_code == 400
    c.post(f"/api/guides/{g['id']}/comments", json={"body": "Looks good"}, headers=hdr(alex))
    listed = c.get(f"/api/guides/{g['id']}/comments", headers=hdr(alex)).json()
    assert [x["body"] for x in listed] == ["Is this the new menu?", "Looks good"]
    assert c.patch(f"/api/comments/{cm['id']}", json={"resolved": True}, headers=hdr(alex)).json()["resolved"]
    # Only the writer (or an admin) deletes.
    alex_c = listed[1]
    assert c.delete(f"/api/comments/{alex_c['id']}", headers=hdr(sam)).status_code == 403
    assert c.delete(f"/api/comments/{cm['id']}", headers=hdr(sam)).status_code == 200
    # Comments on a private guide are invisible to others.
    p = guide(c, headers=hdr(alex))
    assert c.get(f"/api/guides/{p['id']}/comments", headers=hdr(sam)).status_code == 404
    assert c.post(f"/api/guides/{p['id']}/comments", json={"body": "hi"}, headers=hdr(sam)).status_code == 404


# ---------- Translation ----------

def test_translation_is_a_linked_copy(env, monkeypatch):
    c, main, db = env
    calls = []

    async def fake(system, user, images=None):
        await asyncio.sleep(0)
        calls.append(system)
        data = json.loads(user)
        if "title" in data:
            return json.dumps({"title": "Guía: " + data["title"], "summary": ""})
        return json.dumps({"text": "ES " + data["text"], "tip": "", "labels": ["Aquí" for _ in data["labels"]]})

    monkeypatch.setattr(main.ai, "_chat", fake)
    monkeypatch.setattr(main.ai, "PROVIDER", "ollama")
    g = guide(c, "Reset password", library="shared")
    s = step(c, g["id"], "Click **Reset**")
    c.patch(f"/api/steps/{s['id']}", json={"annotations": [{"type": "text", "x": .1, "y": .1, "text": "Here"}],
                                            "redactions": [{"x": 0, "y": 0, "w": .2, "h": .2}]}, headers=H)
    job = c.post(f"/api/guides/{g['id']}/translate", json={"language": "Spanish"}, headers=H).json()
    for _ in range(100):
        job = c.get(f"/api/jobs/{job['id']}", headers=H).json()
        if job["status"] in ("done", "error"):
            break
        __import__("time").sleep(0.02)
    assert job["status"] == "done", job
    assert all("Spanish" in sys for sys in calls)
    t = c.get(f"/api/guides/{job['guide_id']}", headers=H).json()
    assert t["title"] == "Guía: Reset password" and t["language"] == "Spanish" and t["library"] == "shared"
    assert t["steps"][0]["text"] == "ES Click **Reset**"
    assert t["steps"][0]["annotations"][0]["text"] == "Aquí"
    assert t["steps"][0]["redactions"] == [{"x": 0, "y": 0, "w": .2, "h": .2}]   # blur carries over
    assert t["source"]["id"] == g["id"] and not t["source"]["stale"]
    assert c.get(f"/g/{t['share_id']}/img/{t['steps'][0]['id']}.jpg").status_code == 200
    src = c.get(f"/api/guides/{g['id']}", headers=H).json()
    assert src["translations"][0]["language"] == "Spanish"
    page = c.get(f"/g/{g['share_id']}").text
    assert "Spanish" in page and f"/g/{t['share_id']}" in page
    # Translating again updates the same copy rather than making another one.
    job2 = c.post(f"/api/guides/{g['id']}/translate", json={"language": "spanish"}, headers=H).json()
    assert job2["guide_id"] == t["id"]
    assert c.post(f"/api/guides/{t['id']}/translate", json={"language": "French"}, headers=H).status_code == 400


# ---------- Folders ----------

def test_folders(env):
    c = env[0]
    guide(c, "A", folder="Onboarding / Accounts ")
    guide(c, "B", folder="Onboarding")
    guide(c, "C", folder="Network")
    assert c.get("/api/folders", headers=H).json() == ["Network", "Onboarding", "Onboarding/Accounts"]
    names = lambda f: sorted(g["title"] for g in c.get("/api/guides", params={"folder": f}, headers=H).json())  # noqa: E731
    assert names("Onboarding") == ["A", "B"]          # includes subfolders
    assert names("Onboarding/Accounts") == ["A"]
    gid = c.get("/api/guides", params={"folder": "Network"}, headers=H).json()[0]["id"]
    c.patch(f"/api/guides/{gid}", json={"folder": ""}, headers=H)
    assert names("Network") == []


# ---------- Pages ----------

def test_pages_collect_guides(env):
    c = env[0]
    alex = setup_admin(c)
    sam = invite_and_join(c, alex, "sam")
    g1 = guide(c, "Get a laptop", headers=hdr(alex), library="shared")
    step(c, g1["id"], "Click **Order**", headers=hdr(alex))
    mine = guide(c, "Sam's private notes", headers=hdr(sam))
    alex_private = guide(c, "Alex only", headers=hdr(alex))
    r = c.post("/api/pages", json={"title": "New starter", "description": "Day one", "library": "shared", "items": [
        {"type": "heading", "text": "Hardware"}, {"type": "guide", "guide_id": g1["id"]},
        {"type": "text", "text": "Then **say hi**."}, {"type": "guide", "guide_id": mine["id"]},
        {"type": "guide", "guide_id": alex_private["id"]}, {"type": "bogus"}]}, headers=hdr(sam))
    assert r.status_code == 200
    p = r.json()
    assert [i["type"] for i in p["items"]] == ["heading", "guide", "text", "guide"]    # Alex's private guide dropped
    assert p["share_url"].startswith("http://guides.test/p/")
    # Alex sees the page, but not the title of Sam's private guide in it.
    seen = c.get(f"/api/pages/{p['id']}", headers=hdr(alex)).json()
    assert seen["items"][3]["hidden"] and seen["items"][3]["title"] is None
    # Alex can edit the shared page without dropping the guide they can't see.
    r = c.patch(f"/api/pages/{p['id']}", json={"items": seen["items"][::-1]}, headers=hdr(alex))
    assert [i["type"] for i in r.json()["items"]] == ["guide", "text", "guide", "heading"]
    assert c.patch(f"/api/pages/{p['id']}", json={"library": "private"}, headers=hdr(alex)).status_code == 403
    html = c.get(f"/p/{p['share_id']}").text
    assert "New starter" in html and "Get a laptop" in html and "Contents" in html and "<strong>say hi</strong>" in html
    assert len(c.get("/api/pages", headers=hdr(alex)).json()) == 1
    assert c.delete(f"/api/pages/{p['id']}", headers=hdr(alex)).status_code == 200       # admin, shared page
    private_page = c.post("/api/pages", json={"title": "Draft"}, headers=hdr(sam)).json()
    assert c.get(f"/api/pages/{private_page['id']}", headers=hdr(alex)).status_code == 404


# ---------- Guide me ----------

def test_guide_json_for_walkthroughs(env):
    c = env[0]
    g = guide(c, "Walk me")
    step(c, g["id"], "Click **Save**")
    data = c.get(f"/g/{g['share_id']}/guide.json").json()
    assert data["title"] == "Walk me"
    st = data["steps"][0]
    assert st["target"] == {"selector": "#save", "label": "Save", "role": "button"}
    assert st["url"] == "https://app.test/page"
    assert st["image_url"].startswith("http://guides.test/g/")
