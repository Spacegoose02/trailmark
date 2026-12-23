"""Private values stay out of text and links, and nobody's work is lost."""
import io
import json
import time

import pytest
from PIL import Image

from test_api import H, add, app_env, client, jpeg, new_guide  # noqa: F401


def click(label="Save", **k):
    return {"kind": "click", "target": {"label": label, "role": "button", "selector": "div:nth-of-type(2)>button"}, **k}


def step_of(client, gid, i=0):
    return client.get(f"/api/guides/{gid}", headers=H).json()["steps"][i]


# ---------- Private values ----------

@pytest.mark.parametrize("value,kept", [("4111 1111 1111 1111", False), ("4111111111111111", False),
                                        ("4111 1111 1111 1112", True), ("2026-12-23", True)])
def test_card_numbers_are_never_quoted(client, value, kept):
    g = new_guide(client)
    s = add(client, g["id"], {"kind": "type", "value": value, "target": {"label": "Number"}}, shot=False)["step"]
    assert (value in s["text"]) is kept
    assert kept or s["text"] == "Fill in **Number**"


def test_automatic_blur_covers_typed_values_too(client, app_env, monkeypatch):
    from app import privacy
    monkeypatch.setattr(privacy, "AUTO", True)
    g = new_guide(client)
    s = add(client, g["id"], {"kind": "type", "value": "jane@corp.com", "target": {"label": "Email"}}, shot=False)["step"]
    assert s["text"] == "Fill in **Email**"


def test_choice_left_out_by_the_recorder(client):
    g = new_guide(client)
    s = add(client, g["id"], {"kind": "select", "target": {"label": "Customer"}}, shot=False)["step"]
    assert s["text"] == "Choose an option from **Customer**"


def test_guide_json_has_no_secrets(client):
    g = client.post("/api/guides", json={"title": "T", "start_url": "https://me:pw@app.test/a?token=SECRET1&tab=2"}, headers=H).json()
    s = add(client, g["id"], click("jane.doe@corp.com", page_title="Inbox of jane.doe",
                                   url="https://app.test/in?view=all&reset_token=SECRET2#access_token=SECRET3"))["step"]
    data = client.get(f"/g/{g['share_id']}/guide.json").json()
    assert data["start_url"] == "https://app.test/a?tab=2"
    assert data["steps"][0]["url"] == "https://app.test/in?view=all"
    assert data["steps"][0]["target"]["label"] == "jane.doe@corp.com"  # still in the text, so not a secret
    client.patch(f"/api/steps/{s['id']}", json={"text": "Open the **account**"}, headers=H)
    text = client.get(f"/g/{g['share_id']}/guide.json").text
    assert "jane" not in text and "SECRET" not in text


def test_public_address_keeps_what_opens_the_page(app_env):
    from app.sharing import public_address as p
    for url in ("https://a.test/index.php?page=users&id=42", "https://a.test/#/users?id=4", "app://notepad", "",
                "https://a.test/t?id=8c5e1f0a-1b2c-4d3e-8f90-123456789abc"):
        assert p(url) == url
    assert p("https://a.test/#/reset?code=x1") == "https://a.test/#/reset"
    assert p("https://a.test/?q=jane@corp.com&p=1") == "https://a.test/?p=1"


# ---------- Restoring ----------

BOX = {"x": .1, "y": .1, "w": .3, "h": .3}


def versions(client, gid):
    return client.get(f"/api/guides/{gid}/versions", headers=H).json()


def restore(client, gid, vid):
    r = client.post(f"/api/guides/{gid}/versions/{vid}/restore", headers=H)
    assert r.status_code == 200, r.text
    return r.json()


def colour(app_env, step_id):
    return Image.open(app_env[1].shot_path(step_id)).getpixel((5, 5))


def png(c):
    b = io.BytesIO()
    Image.new("RGB", (800, 500), c).save(b, "PNG")
    return b.getvalue()


def test_restoring_keeps_blur_added_since(client):
    g = new_guide(client)
    a, b = (add(client, g["id"], click(x))["step"] for x in ("A", "B"))
    client.patch(f"/api/steps/{a['id']}", json={"text": "x"}, headers=H)
    old = versions(client, g["id"])[0]["id"]
    for s in (a, b):
        client.patch(f"/api/steps/{s['id']}", json={"redactions": [BOX]}, headers=H)
    client.delete(f"/api/steps/{b['id']}", headers=H)
    out = restore(client, g["id"], old)["steps"]
    assert [s["redactions"] for s in out] == [[BOX], [BOX]]  # also on the step that was deleted since
    assert out[0]["text"] == a["text"]


def test_restoring_brings_back_a_replaced_picture(client, app_env):
    g = new_guide(client)
    s = add(client, g["id"], click(click_x=5, click_y=5, vw=1600, vh=1000))["step"]
    client.patch(f"/api/steps/{s['id']}", json={"redactions": [BOX]}, headers=H)
    first = colour(app_env, s["id"])

    def replace(c):
        assert client.put(f"/api/steps/{s['id']}/screenshot", files={"screenshot": ("x.png", png(c))}, headers=H).status_code == 200
    replace((0, 0, 255))
    replace((0, 255, 0))
    client.delete(f"/api/steps/{s['id']}", headers=H)
    vs = versions(client, g["id"])   # newest first: before delete (green), before 2nd (blue), before 1st (recorded)
    out = restore(client, g["id"], vs[2]["id"])["steps"][0]
    assert colour(app_env, s["id"]) == first and out["redactions"] == [BOX] and out["click_x"] == 5
    out = restore(client, g["id"], vs[1]["id"])["steps"][0]
    assert colour(app_env, s["id"])[2] > 200 and out["redactions"] == []  # the blur belonged to the other picture
    restore(client, g["id"], vs[0]["id"])
    assert colour(app_env, s["id"])[1] > 200
    restore(client, g["id"], vs[2]["id"])
    assert colour(app_env, s["id"]) == first
    client.delete(f"/api/guides/{g['id']}", headers=H)
    client.delete(f"/api/trash/{g['id']}", headers=H)
    assert not list(app_env[1].SHOTS_DIR.rglob(f"{s['id']}*"))


def test_restoring_a_step_that_had_no_picture(client, app_env):
    g = new_guide(client)
    s = client.post(f"/api/guides/{g['id']}/steps/manual", json={"text": "Wait"}, headers=H).json()
    client.put(f"/api/steps/{s['id']}/screenshot", files={"screenshot": ("x.png", png((0, 0, 255)))}, headers=H)
    out = restore(client, g["id"], versions(client, g["id"])[0]["id"])["steps"][0]
    assert out["image_url"] is None
    out = restore(client, g["id"], versions(client, g["id"])[0]["id"])["steps"][0]
    assert out["image_url"] and colour(app_env, s["id"])[2] > 200


# ---------- AI polish ----------

def polish(client, gid):
    job = client.post(f"/api/guides/{gid}/polish", headers=H).json()
    for _ in range(100):
        job = client.get(f"/api/jobs/{job['id']}", headers=H).json()
        if job["status"] in ("done", "error"):
            return job
        time.sleep(.03)
    raise AssertionError("still running")


def model(monkeypatch, ai, during=None, fail_at=None):
    calls = []

    async def chat(system, user, images=None):
        calls.append(user)
        if len(calls) == fail_at:
            raise ai.AIError("out of memory")
        if during:
            during(len(calls))
        return json.dumps({"title": "AI title", "summary": "AI summary"} if system == ai.GUIDE_SYSTEM
                          else {"text": f"AI {len(calls)}", "tip": "AI tip"})
    monkeypatch.setattr(ai, "chat", chat)
    return calls


def test_polish_keeps_tips(client, app_env, monkeypatch):
    calls = model(monkeypatch, app_env[2])
    g = new_guide(client)
    a, _ = (add(client, g["id"], click(x), shot=False)["step"] for x in ("A", "B"))
    client.patch(f"/api/steps/{a['id']}", json={"tip": "Ask Dana first"}, headers=H)
    polish(client, g["id"])
    assert [step_of(client, g["id"], i)["tip"] for i in (0, 1)] == ["Ask Dana first", "AI tip"]
    assert "Ask Dana first" in calls[0] and "TIP" not in calls[1]


def test_polish_leaves_edits_made_meanwhile(client, app_env, monkeypatch):
    main, db, ai, _ = app_env
    g = new_guide(client, "Mine")
    ids = [add(client, g["id"], click(x), shot=False)["step"]["id"] for x in "ABCD"]

    def during(n):
        if n == 1:
            db.update_step(ids[0], {"text": "Edited A"})   # the step being rewritten
            db.update_step(ids[1], {"text": "Edited B"})   # one that is still to come
            db.delete_step(ids[2])
            db.update_guide(g["id"], {"title": "Edited title"})
    model(monkeypatch, ai, during)
    job = polish(client, g["id"])
    assert job["status"] == "done"
    out = client.get(f"/api/guides/{g['id']}", headers=H).json()
    assert [s["text"] for s in out["steps"]] == ["Edited A", "Edited B", "AI 2"]
    assert out["title"] == "Edited title" and out["description"] == "AI summary"
    out = client.put(f"/api/guides/{g['id']}/bulk", json=job["before"], headers=H).json()  # Undo
    assert [s["text"] for s in out["steps"]] == ["Edited A", "Edited B", "Click **D**"]
    assert out["title"] == "Edited title" and out["description"] == ""


def test_polish_that_fails_half_way_can_be_undone(client, app_env, monkeypatch):
    model(monkeypatch, app_env[2], fail_at=2)
    g = new_guide(client)
    for x in "AB":
        add(client, g["id"], click(x), shot=False)
    job = polish(client, g["id"])
    assert job["status"] == "error" and len(job["before"]["steps"]) == 1
    out = client.put(f"/api/guides/{g['id']}/bulk", json=job["before"], headers=H).json()
    assert [s["text"] for s in out["steps"]] == ["Click **A**", "Click **B**"] and out["title"] == "Test guide"


# ---------- Search and passwords ----------

def test_search_ignores_case_in_any_language(client):
    for t in ("Über uns", "Открыть заявку", "E\u0301cran"):
        new_guide(client, t)
    for q in ("über", "ÜBER", "открыть", "Открыть", "\u00e9cran", "Écran"):
        assert len(client.get("/api/guides", params={"q": q}, headers=H).json()) == 1, q


def test_changing_the_password_signs_out_other_devices(client):
    pw, new = "a-long-password", "another-password"
    mine = client.post("/api/auth/setup", json={"setup_key": "test-token", "username": "sam", "password": pw}).json()["token"]
    other = client.post("/api/auth/login", json={"username": "sam", "password": pw}).json()["token"]
    me = lambda t: client.get("/api/me", headers={"Authorization": f"Bearer {t}"}).status_code  # noqa: E731
    r = client.put("/api/me/password", json={"current": pw, "password": new}, headers={"Authorization": f"Bearer {mine}"})
    assert r.json() == {"ok": True, "signed_out": 1}
    assert me(mine) == 200 and me(other) == 401
