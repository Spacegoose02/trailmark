"""API keys, whole guides in one call, Markdown links, the API spec and the MCP endpoint."""
import base64
import importlib
import io
import json
import socket
import threading
import time
from typing import get_args

import anyio
import httpx2
import pytest
import uvicorn
from fastapi.testclient import TestClient
from mcp.client import Client
from mcp.client.streamable_http import streamable_http_client
from PIL import Image

KEY = "setup-key"
SECRET = "https://hr.test/reset?token=s3cret"


@pytest.fixture()
def env(tmp_path, monkeypatch):
    monkeypatch.setenv("TRAILMARK_DATA", str(tmp_path))
    monkeypatch.setenv("TRAILMARK_TOKEN", KEY)
    monkeypatch.setenv("TRAILMARK_PUBLIC_URL", "http://guides.test")
    monkeypatch.delenv("RACKY_URL", raising=False)
    from app import accounts, ai, api_keys, db, main, mcp_server, racky
    for m in (db, accounts, api_keys, ai, racky, mcp_server, main):
        importlib.reload(m)
    with TestClient(main.app) as c:
        yield c, main


def hdr(token):
    return {"Authorization": f"Bearer {token}"}


def admin(c):
    return c.post("/api/auth/setup", json={"setup_key": KEY, "username": "alex", "password": "correct horse 1",
                                           "display_name": "Alex Admin"}).json()["token"]


def join(c, admin_token, username):
    r = c.post("/api/admin/users", json={"username": username}, headers=hdr(admin_token)).json()
    invite = r["invite_url"].rsplit("/", 1)[1]
    return c.post(f"/api/auth/invite/{invite}", json={"password": f"{username} password!"}).json()["token"]


def make_key(c, token, access, **kw):
    r = c.post("/api/keys", json={"name": f"{access} key", "access": access, **kw}, headers=hdr(token))
    assert r.status_code == 200, r.text
    return r.json()["key"]


def picture():
    b = io.BytesIO()
    Image.new("RGB", (800, 500), (240, 240, 250)).save(b, "PNG")
    return base64.b64encode(b.getvalue()).decode()


def guide(c, token, title="VPN", **kw):
    r = c.post("/api/guides", json={"title": title, "steps": [{"text": "Open **VPN**", "tip": "Ask IT"}], **kw},
               headers=hdr(token))
    assert r.status_code == 200, r.text
    return r.json()


# ---------- API keys ----------

def test_read_key_reads_and_nothing_else(env):
    c = env[0]
    a = admin(c)
    g = guide(c, a, library="shared")
    k = hdr(make_key(c, a, "read"))
    assert c.get("/api/guides", headers=k).json()[0]["title"] == "VPN"
    assert c.get(f"/api/guides/{g['id']}", headers=k).status_code == 200
    assert c.get("/api/ping", headers=k).json()["access"] == "read"
    # Every call in the API that isn't a GET is refused, including ones added later.
    for path, ops in c.get("/api/openapi.json").json()["paths"].items():
        for method, op in ops.items():
            if method == "get" or not op.get("security"):
                continue
            url = path.replace("{guide_id}", g["id"]).replace("{step_id}", g["steps"][0]["id"])
            r = c.request(method, url.replace("{", "").replace("}", ""), headers=k)
            assert r.status_code == 403, (method, path, r.status_code)


def test_draft_key_only_touches_own_private_guides(env):
    c = env[0]
    a = admin(c)
    sam = join(c, a, "sam")
    shared = guide(c, sam, "Shared", library="shared")
    secret = guide(c, a, "Alex private")
    k = hdr(make_key(c, sam, "draft"))
    mine = c.post("/api/guides", json={"title": "Draft", "steps": [{"text": "One"}]}, headers=k).json()
    assert mine["library"] == "private" and mine["is_mine"]
    sid = mine["steps"][0]["id"]
    assert c.patch(f"/api/steps/{sid}", json={"text": "Two"}, headers=k).status_code == 200
    assert c.patch(f"/api/guides/{mine['id']}", json={"title": "Better"}, headers=k).status_code == 200
    assert c.post(f"/api/guides/{mine['id']}/steps/manual", json={"text": "Three"}, headers=k).status_code == 200
    # Not shared guides (even their own), not sharing, not deleting guides, and no hint about private ones.
    assert c.post("/api/guides", json={"title": "x", "library": "shared"}, headers=k).status_code == 403
    assert c.patch(f"/api/guides/{mine['id']}", json={"library": "shared"}, headers=k).status_code == 403
    assert c.patch(f"/api/guides/{shared['id']}", json={"title": "x"}, headers=k).status_code == 403
    assert c.patch(f"/api/steps/{shared['steps'][0]['id']}", json={"text": "x"}, headers=k).status_code == 403
    assert c.delete(f"/api/guides/{mine['id']}", headers=k).status_code == 403
    assert c.post(f"/api/guides/{mine['id']}/polish", headers=k).status_code == 403
    for gid in (secret["id"], "nope"):
        assert c.patch(f"/api/guides/{gid}", json={"title": "x"}, headers=k).status_code == 404
    assert c.patch(f"/api/steps/{secret['steps'][0]['id']}", json={"text": "x"}, headers=k).status_code == 404


def test_write_key_edits_but_never_administers(env):
    c = env[0]
    a = admin(c)
    sam = join(c, a, "sam")
    g = guide(c, sam, library="shared")
    k = hdr(make_key(c, a, "write"))
    assert c.patch(f"/api/guides/{g['id']}", json={"title": "New"}, headers=k).status_code == 200
    assert c.delete(f"/api/guides/{g['id']}", headers=k).status_code == 403  # Alex may as admin, their key may not
    assert c.get("/api/admin/users", headers=k).status_code == 403
    assert c.get("/api/keys", headers=k).status_code == 403
    assert c.get("/api/%6Beys", headers=k).status_code == 403
    assert c.post("/api/keys", json={"name": "more", "access": "write"}, headers=k).status_code == 403
    assert c.put("/api/me/password", json={"current": "correct horse 1", "password": "x" * 12}, headers=k).status_code == 403
    me = c.get("/api/me", headers=k).json()
    assert me["devices"] == [] and me["is_admin"] is False


def test_keys_expire_get_revoked_and_are_stored_hashed(env):
    c, main = env
    a = admin(c)
    sam = join(c, a, "sam")
    k = make_key(c, sam, "read", expires_in_days=1)
    listed = c.get("/api/keys", headers=hdr(sam)).json()[0]
    assert "key" not in listed and listed["hint"] == k[-4:] and not listed["expired"]
    with main.db.conn() as con:
        assert k not in json.dumps([list(r) for r in con.execute("SELECT * FROM api_keys")])
        con.execute("UPDATE api_keys SET expires_at=?", (time.time() - 1,))
    assert c.get("/api/guides", headers=hdr(k)).status_code == 401
    k = make_key(c, sam, "read")
    kid = c.get("/api/keys", headers=hdr(sam)).json()[0]["id"]
    c.delete(f"/api/keys/{kid}", headers=hdr(a))  # someone else's key: nothing happens
    assert c.get("/api/guides", headers=hdr(k)).status_code == 200
    c.delete(f"/api/keys/{kid}", headers=hdr(sam))
    assert c.get("/api/guides", headers=hdr(k)).status_code == 401
    # Disabling someone removes their keys for good.
    k = make_key(c, sam, "read")
    sam_id = c.get("/api/me", headers=hdr(sam)).json()["id"]
    for off in (True, False):
        c.patch(f"/api/admin/users/{sam_id}", json={"disabled": off}, headers=hdr(a))
        assert c.get("/api/guides", headers=hdr(k)).status_code == 401


# ---------- Whole guides and Markdown ----------

def test_whole_guide_in_one_call(env):
    c = env[0]
    a = admin(c)
    g = c.post("/api/guides", headers=hdr(a), json={
        "title": "Reset a password", "description": "For locked-out users", "folder": "Accounts",
        "steps": [{"text": "Open **Users**", "image": picture()},
                  {"text": "Click **Reset**", "tip": "Tell them", "image": "data:image/png;base64," + picture()},
                  {"text": "Done"}]}).json()
    assert g["description"] == "For locked-out users" and g["folder"] == "Accounts"
    assert [s["text"] for s in g["steps"]] == ["Open **Users**", "Click **Reset**", "Done"]
    assert [bool(s["image_url"]) for s in g["steps"]] == [True, True, False]
    assert c.get(g["steps"][0]["image_url"]).headers["content-type"] == "image/jpeg"
    # One bad picture: nothing is created, and the error says which step.
    r = c.post("/api/guides", headers=hdr(a), json={"title": "Bad", "steps": [{"text": "a"}, {"text": "b", "image": "nope"}]})
    assert r.status_code == 400 and "step 2" in r.json()["detail"]
    assert len(c.get("/api/guides", headers=hdr(a)).json()) == 1


def recorded(c, token):
    """A recorded guide whose page address and button label hold things its text doesn't show."""
    g = c.post("/api/guides", json={"title": "Payroll", "start_url": SECRET, "library": "shared"}, headers=hdr(token)).json()
    ev = {"kind": "click", "url": SECRET, "page_title": "Jane Doe", "click_x": 5, "click_y": 5, "vw": 800, "vh": 500,
          "target": {"label": "Jane Doe, 123-45-6789", "role": "button", "selector": "#jane"}}
    s = c.post(f"/api/guides/{g['id']}/steps", data={"event": json.dumps(ev)}, headers=hdr(token),
               files={"screenshot": ("s.png", base64.b64decode(picture()), "image/png")}).json()["step"]
    c.patch(f"/api/steps/{s['id']}", json={"text": "Click the **employee**", "tip": "Any of them"}, headers=hdr(token))
    return c.get(f"/api/guides/{g['id']}", headers=hdr(token)).json()


def test_markdown_link_shows_only_what_the_share_page_shows(env):
    c = env[0]
    a = admin(c)
    g = recorded(c, a)
    assert g["markdown_url"] == f"http://guides.test/g/{g['share_id']}/guide.md"
    r = c.get(f"/g/{g['share_id']}/guide.md")
    assert r.headers["content-type"].startswith("text/markdown")
    assert "# Payroll" in r.text and "1. Click the **employee**" in r.text and "**Tip:** Any of them" in r.text
    assert f"![Step 1](http://guides.test/g/{g['share_id']}/img/{g['steps'][0]['id']}.jpg)" in r.text
    for hidden in ("s3cret", "hr.test", "Jane", "123-45", "#jane"):
        assert hidden not in r.text
    assert c.get("/g/nope/guide.md").status_code == 404
    assert 'type="text/markdown"' in c.get(f"/g/{g['share_id']}").text


# ---------- API spec ----------

def test_spec_describes_sign_in_and_real_responses(env):
    c, main = env
    a = admin(c)
    spec = c.get("/api/openapi.json").json()
    assert spec["components"]["securitySchemes"]["Bearer"]["scheme"] == "bearer"
    op = spec["paths"]["/api/guides/{guide_id}"]["get"]
    assert op["security"] == [{"Bearer": []}] and {"200", "401", "404"} <= set(op["responses"])
    assert "security" not in spec["paths"]["/api/auth/login"]["post"]

    g = recorded(c, a)
    h = hdr(a)
    c.post(f"/api/guides/{g['id']}/comments", json={"body": "Hi"}, headers=h)
    c.post("/api/pages", json={"title": "P", "items": [{"type": "guide", "guide_id": g["id"]}]}, headers=h)
    make_key(c, a, "read")
    s = main.schemas
    for path, model in {
        f"/api/guides/{g['id']}": s.Guide, "/api/guides": list[s.GuideSummary], "/api/me": s.Me, "/api/ping": s.Ping,
        "/api/keys": list[s.ApiKey], f"/api/guides/{g['id']}/stats": s.Stats, "/api/downloads": s.Downloads,
        f"/api/guides/{g['id']}/versions": list[s.Version], f"/api/guides/{g['id']}/comments": list[s.MyComment],
        "/api/pages": list[s.PageSummary], "/api/integrations": s.Integrations, "/api/privacy": s.Privacy,
        "/api/admin/users": list[s.User],
    }.items():
        got = c.get(path, headers=h).json()
        item = get_args(model)[0] if isinstance(got, list) else model
        for row in got if isinstance(got, list) else [got]:
            item.model_validate(row)
            assert set(row) == set(item.model_fields), path
        assert got, path


# ---------- MCP ----------

@pytest.fixture()
def server(env):
    """The app on a real port, because the MCP client speaks HTTP."""
    c, main = env
    sock = socket.socket()
    sock.bind(("127.0.0.1", 0))
    srv = uvicorn.Server(uvicorn.Config(main.app, log_level="warning"))
    t = threading.Thread(target=srv.run, kwargs={"sockets": [sock]}, daemon=True)
    t.start()
    while not srv.started:
        time.sleep(0.02)
    yield c, f"http://127.0.0.1:{sock.getsockname()[1]}/mcp"
    srv.should_exit = True
    t.join(10)


def with_client(url, key, fn, mode="auto"):
    async def go():
        async with httpx2.AsyncClient(headers=hdr(key)) as http:
            async with Client(streamable_http_client(url, http_client=http), mode=mode) as client:
                return await fn(client)
    return anyio.run(go)


@pytest.mark.parametrize("mode", ["auto", "legacy"])
def test_mcp_search_read_and_draft(server, mode):
    c, url = server
    a = admin(c)
    sam = join(c, a, "sam")
    g = recorded(c, a)
    secret = guide(c, a, "Alex private")
    k = make_key(c, sam, "draft")

    async def use(client):
        tools = {t.name: t for t in (await client.list_tools()).tools}
        assert set(tools) == {"search_guides", "read_guide", "view_screenshot", "create_draft"}
        assert tools["read_guide"].annotations.read_only_hint and not tools["create_draft"].annotations.read_only_hint
        found = (await client.call_tool("search_guides", {"query": "employee"})).structured_content
        assert found["total"] == 1 and found["guides"][0]["id"] == g["id"]
        assert found["guides"][0]["link"] == g["share_url"]
        everything = await client.call_tool("search_guides", {})
        read = await client.call_tool("read_guide", {"guide": g["share_url"]})  # a pasted share link works like an id
        assert "Click the **employee**" in read.content[0].text
        for out in (everything, read):
            assert not any(x in str(out) for x in ("s3cret", "hr.test", "Jane", "Alex private"))
        img = await client.call_tool("view_screenshot", {"guide": g["id"], "step": 1})
        assert img.content[0].mime_type == "image/jpeg"
        assert (await client.call_tool("view_screenshot", {"guide": g["id"], "step": 2})).is_error
        for ref in (secret["id"], secret["share_url"]):
            assert (await client.call_tool("read_guide", {"guide": ref})).is_error
        return (await client.call_tool("create_draft", {
            "title": "Map a drive", "summary": "For new laptops", "folder": "Setup",
            "steps": [{"text": "Open **Explorer**"}, {"text": "Click **Map**", "tip": "Use Z:"}]})).structured_content

    draft = with_client(url, k, use, mode)
    got = c.get(f"/api/guides/{draft['id']}", headers=hdr(sam)).json()
    assert got["library"] == "private" and got["folder"] == "Setup" and got["steps"][1]["tip"] == "Use Z:"
    assert draft["edit_link"] == f"http://guides.test/app/#/guide/{draft['id']}"
    assert c.get(f"/api/guides/{draft['id']}", headers=hdr(a)).status_code == 404


def test_mcp_read_key_cant_draft_and_needs_an_api_key(server):
    c, url = server
    a = admin(c)
    k = make_key(c, a, "read")

    async def use(client):
        return await client.call_tool("create_draft", {"title": "x", "steps": [{"text": "y"}]})

    r = with_client(url, k, use)
    assert r.is_error and "read-only" in r.content[0].text
    assert c.get("/api/guides", headers=hdr(a)).json() == []
    for headers in ({}, hdr("tmk_wrong"), hdr(a), hdr(KEY)):  # sign-in tokens and the server key are refused too
        assert c.post("/mcp", json={}, headers=headers).status_code == 401
