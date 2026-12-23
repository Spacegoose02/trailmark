"""Turning off and replacing share links, the trash, handing over a leaver's guides, and "check again" reminders."""
import time

from test_accounts import KEY, hdr, invite_and_join, setup_admin
from test_features import env, guide, step  # noqa: F401  (env is a fixture)

SYS = hdr(KEY)


def path(url):
    return url.replace("http://guides.test", "")


def people(c):
    admin = hdr(setup_admin(c))
    sam = hdr(invite_and_join(c, admin["Authorization"][7:], "sam"))
    kim = hdr(invite_and_join(c, admin["Authorization"][7:], "kim"))
    return admin, sam, kim


def uid(c, headers):
    return c.get("/api/me", headers=headers).json()["id"]


# ---------- Share links ----------

def test_link_off_stops_every_public_address_but_not_the_editor(env):  # noqa: F811
    c = env[0]
    _, sam, _ = people(c)
    g = guide(c, "VPN", sam)
    s = step(c, g["id"], headers=sam)
    base = path(g["share_url"])
    public = [base, f"{base}?embed=1", f"{base}/guide.json", f"{base}/img/{s['id']}.jpg", f"{base}/export.html",
              f"{base}/export.docx", f"{base}/export.md.zip"]
    assert [c.get(p).status_code for p in public] == [200] * 7
    before = c.get(f"/api/guides/{g['id']}", headers=sam).json()["updated_at"]

    off = c.put(f"/api/guides/{g['id']}/link", json={"on": False}, headers=sam).json()
    assert off["link_on"] is False and off["updated_at"] == before
    assert [c.get(p).status_code for p in public] == [404] * 7
    assert "link doesn't work" in c.get(base).text and "VPN" not in c.get(base).text
    # The editor still shows pictures and downloads, without a share link.
    assert c.get(off["steps"][0]["image_url"]).headers["content-type"] == "image/jpeg"
    assert c.get(c.get("/api/guides", headers=sam).json()[0]["cover_url"]).status_code == 200
    assert {k: c.get(u).status_code for k, u in off["downloads"].items()} == {
        "view": 200, "pdf": 200, "export.docx": 200, "export.html": 200, "export.md.zip": 200}
    assert base not in c.get(off["downloads"]["view"]).text

    c.put(f"/api/guides/{g['id']}/link", json={"on": True}, headers=sam)
    assert c.get(base).status_code == 200


def test_replaced_link(env):  # noqa: F811
    c = env[0]
    _, sam, _ = people(c)
    g = guide(c, "VPN", sam)
    s = step(c, g["id"], headers=sam)
    c.put(f"/api/guides/{g['id']}/link", json={"on": False}, headers=sam)
    new = c.put(f"/api/guides/{g['id']}/link", json={"replace": True}, headers=sam).json()
    assert new["link_on"] and new["share_url"] != g["share_url"]
    assert c.get(path(g["share_url"])).status_code == 404
    assert c.get(f"{path(g['share_url'])}/img/{s['id']}.jpg").status_code == 404
    assert c.get(path(new["share_url"])).status_code == 200


def test_who_can_change_a_link(env):  # noqa: F811
    c = env[0]
    admin, sam, kim = people(c)
    private, shared = guide(c, "Mine", sam), guide(c, "Ours", sam, library="shared")
    url = "/api/guides/{}/link".format
    assert c.put(url(private["id"]), json={"on": False}, headers=kim).status_code == 404
    assert c.put(url(private["id"]), json={"on": False}, headers=admin).status_code == 404
    assert c.put(url(shared["id"]), json={"on": False}, headers=kim).status_code == 403
    assert c.get(f"/api/guides/{shared['id']}", headers=kim).json()["can_manage_link"] is False
    assert c.put(url(shared["id"]), json={"on": False}, headers=admin).status_code == 200


def test_signed_addresses_expire_and_cannot_be_guessed(env, monkeypatch):  # noqa: F811
    c, main, _ = env
    _, sam, _ = people(c)
    g = guide(c, "VPN", sam)
    s = step(c, g["id"], headers=sam)
    full = c.get(f"/api/guides/{g['id']}", headers=sam).json()
    img, dl = full["steps"][0]["image_url"], full["downloads"]["export.html"]
    assert c.get(f"/api/img/{s['id']}.jpg").status_code == 403
    assert c.get(f"/api/img/{s['id']}.jpg?k=é").status_code == 403
    assert c.get(f"/api/guides/{g['id']}/open/view?k={img.split('k=')[1][:32]}").status_code == 403
    now = time.time()
    monkeypatch.setattr(main.time, "time", lambda: now + 3 * 86400)
    assert c.get(img).status_code == 403 and c.get(dl).status_code == 403


def test_pages_have_links_too_and_leave_out_guides_whose_link_is_off(env):  # noqa: F811
    c = env[0]
    _, sam, kim = people(c)
    g = guide(c, "Secret steps", sam)
    step(c, g["id"], headers=sam)
    p = c.post("/api/pages", json={"title": "Pack", "items": [{"type": "guide", "guide_id": g["id"]}]}, headers=sam).json()
    url = path(p["share_url"])
    assert "Secret steps" in c.get(url).text
    c.put(f"/api/guides/{g['id']}/link", json={"on": False}, headers=sam)
    assert "Secret steps" not in c.get(url).text
    assert c.get(f"/api/pages/{p['id']}", headers=sam).json()["items"][0]["link_off"] is True
    assert c.put(f"/api/pages/{p['id']}/link", json={"on": False}, headers=kim).status_code == 404
    assert c.put(f"/api/pages/{p['id']}/link", json={"on": False}, headers=sam).json()["link_on"] is False
    assert c.get(url).status_code == 404
    new = c.put(f"/api/pages/{p['id']}/link", json={"replace": True}, headers=sam).json()
    assert c.get(url).status_code == 404 and c.get(path(new["share_url"])).status_code == 200


def test_language_links_skip_translations_that_are_off_or_deleted(env):  # noqa: F811
    c, _, db = env
    a, b = guide(c, "English", SYS), guide(c, "Spanish", SYS)
    db.update_guide(b["id"], {"source_id": a["id"], "language": "Spanish"})
    b_link = path(b["share_url"])
    assert b_link in c.get(path(a["share_url"])).text
    c.put(f"/api/guides/{b['id']}/link", json={"on": False}, headers=SYS)
    assert b_link not in c.get(path(a["share_url"])).text
    c.put(f"/api/guides/{b['id']}/link", json={"on": True}, headers=SYS)
    c.delete(f"/api/guides/{b['id']}", headers=SYS)
    assert b_link not in c.get(path(a["share_url"])).text
    assert c.get(f"/api/guides/{a['id']}", headers=SYS).json()["translations"] == []


# ---------- Trash ----------

def test_delete_and_restore(env):  # noqa: F811
    c, _, db = env
    _, sam, _ = people(c)
    g = guide(c, "VPN", sam, folder="Network", team="Ops")
    s = step(c, g["id"], headers=sam)
    img = c.get(f"/api/guides/{g['id']}", headers=sam).json()["steps"][0]["image_url"]
    page = c.post("/api/pages", json={"title": "Pack", "items": [{"type": "guide", "guide_id": g["id"]}]}, headers=sam).json()
    assert c.delete(f"/api/guides/{g['id']}", headers=sam).status_code == 200

    assert c.get("/api/guides", headers=sam).json() == []
    assert c.get("/api/folders", headers=sam).json() == [] and "Ops" not in c.get("/api/teams", headers=sam).json()
    assert c.get(f"/api/guides/{g['id']}", headers=sam).status_code == 404
    assert c.patch(f"/api/steps/{s['id']}", json={"text": "x"}, headers=sam).status_code == 404
    assert c.get(path(g["share_url"])).status_code == 404 and c.get(img).status_code == 404
    # Editing a page while the guide is in the trash doesn't lose its place.
    items = c.get(f"/api/pages/{page['id']}", headers=sam).json()["items"]
    assert items[0]["missing"] is True
    c.patch(f"/api/pages/{page['id']}", json={"items": items}, headers=sam)

    trash = c.get("/api/trash", headers=sam).json()
    assert [t["title"] for t in trash["guides"]] == ["VPN"] and trash["days"] == 30
    assert trash["guides"][0]["step_count"] == 1
    back = c.post(f"/api/trash/{g['id']}/restore", headers=sam).json()
    assert back["folder"] == "Network" and len(back["steps"]) == 1
    assert c.get(path(g["share_url"])).status_code == 200 and c.get(img).status_code == 200
    assert c.get(f"/api/pages/{page['id']}", headers=sam).json()["items"][0]["title"] == "VPN"
    assert c.get("/api/trash", headers=sam).json()["guides"] == []


def test_trash_is_only_open_to_people_who_could_delete(env):  # noqa: F811
    c = env[0]
    admin, sam, kim = people(c)
    private, shared = guide(c, "Mine", sam), guide(c, "Ours", sam, library="shared")
    for g in (private, shared):
        c.delete(f"/api/guides/{g['id']}", headers=sam)
    titles = lambda h: sorted(t["title"] for t in c.get("/api/trash", headers=h).json()["guides"])  # noqa: E731
    assert titles(sam) == ["Mine", "Ours"] and titles(admin) == ["Ours"] and titles(kim) == []
    for h in (admin, kim):
        assert c.post(f"/api/trash/{private['id']}/restore", headers=h).status_code == 404
        assert c.delete(f"/api/trash/{private['id']}", headers=h).status_code == 404
    live = guide(c, "Live", sam)  # a guide that isn't in the trash can't be removed for good
    assert c.delete(f"/api/trash/{live['id']}", headers=sam).status_code == 404
    assert c.post(f"/api/trash/{shared['id']}/restore", headers=admin).status_code == 200


def test_delete_for_good_and_expiry_remove_the_pictures(env):  # noqa: F811
    c, main, db = env
    a, b, keep = (guide(c, t, SYS) for t in ("A", "B", "Keep"))
    sa, sb, sk = (step(c, g["id"]) for g in (a, b, keep))
    step(c, a["id"])
    c.delete(f"/api/steps/{sa['id']}", headers=SYS)  # its picture now sits in shots/trash
    for g in (a, b, keep):
        c.delete(f"/api/guides/{g['id']}", headers=SYS)
    assert c.delete(f"/api/trash/{a['id']}", headers=SYS).status_code == 200
    with db.conn() as con:
        con.execute("UPDATE guides SET deleted_at=? WHERE id=?", (time.time() - 31 * 86400, b["id"]))
    main._empty_expired()
    assert [t["title"] for t in c.get("/api/trash", headers=SYS).json()["guides"]] == ["Keep"]
    left = {f.name[:32] for f in db.SHOTS_DIR.rglob("*.jpg")}
    assert left == {sk["id"]}


# ---------- Handover ----------

def test_handover(env):  # noqa: F811
    c = env[0]
    admin, sam, kim = people(c)
    private, shared, gone = guide(c, "Private", sam), guide(c, "Shared", sam, library="shared"), guide(c, "Gone", sam)
    c.delete(f"/api/guides/{gone['id']}", headers=sam)
    c.post("/api/pages", json={"title": "Pack"}, headers=sam)
    kims = guide(c, "Kim's own", kim)
    sam_id, kim_id = uid(c, sam), uid(c, kim)
    url = f"/api/admin/users/{sam_id}/handover"

    # Not while they still work here, and not by someone who isn't an admin.
    assert c.get(url, headers=admin).status_code == 409
    assert c.post(url, json={"to": kim_id}, headers=admin).status_code == 409
    c.patch(f"/api/admin/users/{sam_id}", json={"disabled": True}, headers=admin)
    assert c.post(url, json={"to": kim_id}, headers=kim).status_code == 403
    assert c.post(url, json={"to": sam_id}, headers=admin).status_code == 400

    assert c.get(url, headers=admin).json() == {"private": 1, "shared": 1, "trash": 1, "pages": 1}
    assert c.post(url, json={"to": kim_id}, headers=admin).json()["to"]["username"] == "kim"
    g = c.get(f"/api/guides/{private['id']}", headers=kim).json()
    assert g["is_mine"] and g["library"] == "private" and g["recorded_by"] == "sam"
    assert c.get(f"/api/guides/{private['id']}", headers=admin).status_code == 404  # still private from admins
    assert c.get(f"/api/guides/{shared['id']}", headers=kim).json()["can_delete"]
    assert c.get(f"/api/guides/{kims['id']}", headers=kim).json()["recorded_by"] is None
    assert [p["title"] for p in c.get("/api/pages", headers=kim).json()] == ["Pack"]
    assert c.post(f"/api/trash/{gone['id']}/restore", headers=kim).status_code == 200
    assert sum(c.get(url, headers=admin).json().values()) == 0


# ---------- Check again ----------

def test_check_again_reminders(env):  # noqa: F811
    c, _, db = env
    _, sam, kim = people(c)
    g, other = guide(c, "VPN", sam, library="shared"), guide(c, "No reminder", sam)
    before = c.get(f"/api/guides/{g['id']}", headers=sam).json()["updated_at"]
    url = f"/api/guides/{g['id']}"
    assert c.put(f"{url}/review", json={"days": -1}, headers=sam).status_code == 400
    r = c.put(f"{url}/review", json={"days": 90}, headers=sam).json()
    assert r["review_days"] == 90 and not r["check_due"] and r["updated_at"] == before
    due = lambda h: [x["title"] for x in c.get("/api/guides?check_due=true", headers=h).json()]  # noqa: E731
    assert due(sam) == []
    with db.conn() as con:
        con.execute("UPDATE guides SET review_due=? WHERE id=?", (time.time() - 5, g["id"]))
    assert due(sam) == due(kim) == ["VPN"]
    assert c.get(url, headers=kim).json()["check_due"] is True
    r = c.post(f"{url}/reviewed", headers=kim).json()
    assert r["reviewed_by"] == "kim" and not r["check_due"] and r["review_due"] > time.time() + 89 * 86400
    assert due(sam) == []
    r = c.put(f"{url}/review", json={"days": 0}, headers=sam).json()
    assert r["review_due"] is None
    assert c.post(f"/api/guides/{other['id']}/reviewed", headers=sam).json()["review_due"] is None


# ---------- With API keys and AI assistants ----------

def test_keys_cannot_delete_for_good(env):  # noqa: F811
    c = env[0]
    _, sam, _ = people(c)
    g = guide(c, "VPN", sam)
    key = hdr(c.post("/api/keys", json={"name": "k", "access": "write"}, headers=sam).json()["key"])
    assert c.delete(f"/api/guides/{g['id']}", headers=key).status_code == 200
    assert c.delete(f"/api/trash/{g['id']}", headers=key).status_code == 403
    assert c.post(f"/api/trash/{g['id']}/restore", headers=key).status_code == 200


def test_markdown_with_the_link_off(env):  # noqa: F811
    c, main, db = env
    _, sam, _ = people(c)
    g = guide(c, "VPN", sam)
    step(c, g["id"], headers=sam)
    link = path(g["share_url"])
    assert f"{link}/img/" in c.get(f"{link}/guide.md").text
    c.put(f"/api/guides/{g['id']}/link", json={"on": False}, headers=sam)
    assert c.get(f"{link}/guide.md").status_code == 404
    md = main.guide_markdown(db.get_guide(g["id"]), "http://guides.test")  # what an assistant reads over MCP
    url = md.split("](http://guides.test")[1].split(")")[0]
    assert link not in md and c.get(url).status_code == 200


def test_new_responses_match_the_spec(env):  # noqa: F811
    c, main, _ = env
    admin, sam, kim = people(c)
    g = guide(c, "VPN", sam)
    c.delete(f"/api/guides/{g['id']}", headers=sam)
    trash = c.get("/api/trash", headers=sam).json()
    main.schemas.Trash.model_validate(trash)
    assert set(trash["guides"][0]) == set(main.schemas.TrashedGuide.model_fields)
    url = f"/api/admin/users/{uid(c, sam)}"
    kim_id = uid(c, kim)
    c.patch(url, json={"disabled": True}, headers=admin)
    main.schemas.HandedOver.model_validate(c.post(f"{url}/handover", json={"to": kim_id}, headers=admin).json())
