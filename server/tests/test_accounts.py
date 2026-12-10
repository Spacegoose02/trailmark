"""Accounts, private/shared libraries and the shared AI queue."""
import asyncio
import importlib
import json

import pytest
from fastapi.testclient import TestClient

KEY = "setup-key"


@pytest.fixture()
def env(tmp_path, monkeypatch):
    monkeypatch.setenv("TRAILMARK_DATA", str(tmp_path))
    monkeypatch.setenv("TRAILMARK_TOKEN", KEY)
    monkeypatch.setenv("TRAILMARK_PUBLIC_URL", "http://guides.test")
    monkeypatch.delenv("RACKY_URL", raising=False)
    from app import accounts, ai, db, main, racky
    for m in (db, accounts, ai, racky, main):
        importlib.reload(m)
    with TestClient(main.app) as c:
        yield c, main, ai, accounts


def hdr(token):
    return {"Authorization": f"Bearer {token}"}


def setup_admin(c):
    r = c.post("/api/auth/setup", json={"setup_key": KEY, "username": "Alex", "password": "correct horse 1",
                                        "display_name": "Alex Admin", "team": "Service desk"})
    assert r.status_code == 200, r.text
    return r.json()["token"]


def invite_and_join(c, admin_token, username, team=""):
    r = c.post("/api/admin/users", json={"username": username, "team": team}, headers=hdr(admin_token)).json()
    invite = r["invite_url"].rsplit("/", 1)[1]
    assert r["invite_url"].startswith("http://guides.test/app/#/invite/")
    assert c.get(f"/api/auth/invite/{invite}").json()["username"] == username
    j = c.post(f"/api/auth/invite/{invite}", json={"password": f"{username} password!", "device": "Laptop"}).json()
    return j["token"]


def test_first_time_setup(env):
    c = env[0]
    assert c.get("/api/auth").json() == {"setup_needed": True}
    bad = c.post("/api/auth/setup", json={"setup_key": "nope", "username": "a1", "password": "x" * 12})
    assert bad.status_code == 403
    token = setup_admin(c)
    assert c.get("/api/auth").json() == {"setup_needed": False}
    me = c.get("/api/me", headers=hdr(token)).json()
    assert me["username"] == "alex" and me["is_admin"] and me["team"] == "Service desk"
    assert c.post("/api/auth/setup", json={"setup_key": KEY, "username": "b2", "password": "x" * 12}).status_code == 409


def test_login_tokens_and_lockout(env):
    c = env[0]
    setup_admin(c)
    assert c.post("/api/auth/login", json={"username": "alex", "password": "wrong password"}).status_code == 401
    ok = c.post("/api/auth/login", json={"username": "ALEX", "password": "correct horse 1", "device": "Windows app: PC1"})
    token = ok.json()["token"]
    assert token.startswith("tm_")
    devices = c.get("/api/me", headers=hdr(token)).json()["devices"]
    assert "Windows app: PC1" in [d["name"] for d in devices]
    # Revoking a device signs it out.
    d = next(d for d in devices if d["name"] == "Windows app: PC1")
    c.delete(f"/api/me/devices/{d['id']}", headers=hdr(token))
    assert c.get("/api/me", headers=hdr(token)).status_code == 401
    for _ in range(8):
        c.post("/api/auth/login", json={"username": "alex", "password": "guess"})
    assert c.post("/api/auth/login", json={"username": "alex", "password": "correct horse 1"}).status_code == 429


def test_passwords_are_hashed(env):
    c, main, _, accounts = env
    setup_admin(c)
    with main.db.conn() as con:
        stored = con.execute("SELECT password_hash FROM users").fetchone()[0]
        tokens = [r[0] for r in con.execute("SELECT token_hash FROM tokens")]
    assert stored.startswith("scrypt$") and "correct horse" not in stored
    assert all(len(t) == 64 for t in tokens)  # sha256 only


def test_private_and_shared_libraries(env):
    c = env[0]
    admin = setup_admin(c)
    sam = invite_and_join(c, admin, "sam", "Networking")
    kim = invite_and_join(c, admin, "kim", "Endpoints")

    mine = c.post("/api/guides", json={"title": "Sam draft"}, headers=hdr(sam)).json()
    assert mine["library"] == "private" and mine["team"] == "Networking"
    shared = c.post("/api/guides", json={"title": "VPN setup", "library": "shared"}, headers=hdr(sam)).json()

    titles = lambda tok, q="": [g["title"] for g in c.get(f"/api/guides{q}", headers=hdr(tok)).json()]
    assert set(titles(sam)) == {"Sam draft", "VPN setup"}
    assert titles(kim) == ["VPN setup"]
    assert titles(admin) == ["VPN setup"]                # admins don't see other people's private guides
    assert titles(sam, "?library=private") == ["Sam draft"]
    assert titles(kim, "?team=Networking") == ["VPN setup"]
    assert "Networking" in c.get("/api/teams", headers=hdr(kim)).json()

    # Kim can't open, edit or delete Sam's private guide (it looks like it doesn't exist).
    assert c.get(f"/api/guides/{mine['id']}", headers=hdr(kim)).status_code == 404
    assert c.patch(f"/api/guides/{mine['id']}", json={"title": "x"}, headers=hdr(kim)).status_code == 404
    step = c.post(f"/api/guides/{mine['id']}/steps", data={"event": json.dumps({"kind": "key", "value": "Enter"})},
                  headers=hdr(sam)).json()["step"]
    assert c.patch(f"/api/steps/{step['id']}", json={"text": "hacked"}, headers=hdr(kim)).status_code == 404
    assert c.delete(f"/api/steps/{step['id']}", headers=hdr(kim)).status_code == 404

    # Shared guides: anyone edits; only the author or an admin deletes; only the author moves it.
    assert c.patch(f"/api/guides/{shared['id']}", json={"title": "VPN setup (Kim)"}, headers=hdr(kim)).status_code == 200
    assert c.patch(f"/api/guides/{shared['id']}", json={"library": "private"}, headers=hdr(kim)).status_code == 403
    assert c.delete(f"/api/guides/{shared['id']}", headers=hdr(kim)).status_code == 403
    g = c.get(f"/api/guides/{shared['id']}", headers=hdr(kim)).json()
    assert g["owner"]["display_name"] == "sam" and g["can_delete"] is False
    assert c.patch(f"/api/guides/{mine['id']}", json={"library": "shared"}, headers=hdr(sam)).json()["library"] == "shared"
    assert "Sam draft" in titles(kim)
    assert c.delete(f"/api/guides/{shared['id']}", headers=hdr(admin)).status_code == 200


def test_admin_only_and_disable(env):
    c = env[0]
    admin = setup_admin(c)
    sam = invite_and_join(c, admin, "sam")
    assert c.get("/api/admin/users", headers=hdr(sam)).status_code == 403
    users = c.get("/api/admin/users", headers=hdr(admin)).json()
    sam_id = next(u["id"] for u in users if u["username"] == "sam")
    c.patch(f"/api/admin/users/{sam_id}", json={"disabled": True}, headers=hdr(admin))
    assert c.get("/api/me", headers=hdr(sam)).status_code == 401
    assert c.post("/api/auth/login", json={"username": "sam", "password": "sam password!"}).status_code == 401
    me_id = c.get("/api/me", headers=hdr(admin)).json()["id"]
    assert c.patch(f"/api/admin/users/{me_id}", json={"disabled": True}, headers=hdr(admin)).status_code == 400
    # A reset link replaces the password and works once.
    c.patch(f"/api/admin/users/{sam_id}", json={"disabled": False}, headers=hdr(admin))
    link = c.post(f"/api/admin/users/{sam_id}/invite", headers=hdr(admin)).json()["invite_url"].rsplit("/", 1)[1]
    assert c.post(f"/api/auth/invite/{link}", json={"password": "short"}).status_code == 400
    assert c.post(f"/api/auth/invite/{link}", json={"password": "a brand new one"}).status_code == 200
    assert c.post(f"/api/auth/invite/{link}", json={"password": "a brand new one"}).status_code == 410
    assert c.post("/api/auth/login", json={"username": "sam", "password": "a brand new one"}).status_code == 200


def test_duplicate_and_bad_usernames(env):
    c = env[0]
    admin = setup_admin(c)
    assert c.post("/api/admin/users", json={"username": "alex"}, headers=hdr(admin)).status_code == 409
    assert c.post("/api/admin/users", json={"username": "no spaces"}, headers=hdr(admin)).status_code == 400


def test_guides_from_before_accounts_go_to_first_admin(env):
    c, main = env[0], env[1]
    old = c.post("/api/guides", json={"title": "Old"}, headers=hdr(KEY)).json()   # server key, before setup
    assert old["library"] == "shared"
    admin = setup_admin(c)
    g = c.get(f"/api/guides/{old['id']}", headers=hdr(admin)).json()
    assert g["owner"]["display_name"] == "Alex Admin" and g["can_delete"]


def test_ai_is_shared_fairly(env, monkeypatch):
    """Two people polish at once: the model is called one step at a time, alternating between their guides."""
    c, main, ai, _ = env
    admin = setup_admin(c)
    sam = invite_and_join(c, admin, "sam")
    calls, running = [], {"now": 0, "max": 0}

    async def fake(system, user, images=None):
        running["now"] += 1
        running["max"] = max(running["max"], running["now"])
        await asyncio.sleep(0.15)  # long enough for the second person to queue up
        running["now"] -= 1
        if "DRAFT: " not in user:
            return '{"title": "T", "summary": "S"}'
        calls.append(user.split("DRAFT: ")[1])
        return json.dumps({"text": "ok " + user.split("DRAFT: ")[1], "tip": ""})

    monkeypatch.setattr(ai, "_chat", fake)
    monkeypatch.setattr(ai, "PROVIDER", "ollama")
    jobs = []
    for who, tok in (("A", admin), ("B", sam)):
        g = c.post("/api/guides", json={"title": who}, headers=hdr(tok)).json()
        for i in range(3):
            c.post(f"/api/guides/{g['id']}/steps/manual", json={"text": f"{who}{i}"}, headers=hdr(tok))
        jobs.append((tok, c.post(f"/api/guides/{g['id']}/polish", headers=hdr(tok)).json()))
    # The same guide can't be polished twice at once: the running job comes back.
    again = c.post(f"/api/guides/{jobs[0][1]['guide_id']}/polish", headers=hdr(admin)).json()
    assert again["id"] == jobs[0][1]["id"]
    assert jobs[1][1]["others"] >= 1
    # Sam can't read Alex's private job.
    assert c.get(f"/api/jobs/{jobs[0][1]['id']}", headers=hdr(sam)).status_code == 404
    for tok, job in jobs:
        for _ in range(200):
            job = c.get(f"/api/jobs/{job['id']}", headers=hdr(tok)).json()
            if job["status"] in ("done", "error"):
                break
            import time
            time.sleep(0.02)
        assert job["status"] == "done", job
    assert running["max"] == 1                             # never two model calls at once on the GPU
    assert calls[:4] in (["A0", "B0", "A1", "B1"], ["B0", "A0", "B1", "A1"])  # taking turns
