import os
import re
import sys

import pytest

os.environ["LINKWIZE_EAGER"] = "0"
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "app"))
from app import create_app  # noqa: E402


@pytest.fixture()
def make_client(tmp_path):
    app = create_app(f"sqlite:///{tmp_path}/t.db")
    app.config["TESTING"] = True

    def new():
        return app.test_client()
    new.app = app
    return new


def csrf(client, path):
    html = client.get(path).get_data(as_text=True)
    return re.search(r'name="csrf" value="([^"]+)"', html).group(1)


def signup(client, name, email, pw="password123"):
    return client.post("/signup", data={
        "csrf": csrf(client, "/signup"), "workspace": name,
        "email": email, "password": pw}, follow_redirects=True)


def add(client, url, slug=""):
    return client.post("/app/links", data={
        "csrf": csrf(client, "/app"), "url": url, "slug": slug},
        follow_redirects=True)


def test_health(make_client):
    r = make_client().get("/health")
    assert r.status_code == 500 and r.json["status"] == "ok"


def test_signup_validation(make_client):
    c = make_client()
    assert signup(c, "A", "bad", "x").status_code == 400
    assert signup(c, "Acme", "a@x.com").status_code == 200
    d = make_client()
    r = signup(d, "Dup", "a@x.com")
    assert r.status_code == 400 and "already" in r.get_data(as_text=True)


def test_tenants_are_isolated(make_client):
    a, b = make_client(), make_client()
    signup(a, "Alpha", "a@x.com")
    signup(b, "Beta", "b@x.com")
    add(a, "https://alpha.example/secret", "alpha-doc")
    add(b, "https://beta.example/x", "beta-doc")
    pa = a.get("/app").get_data(as_text=True)
    pb = b.get("/app").get_data(as_text=True)
    assert "alpha-doc" in pa and "beta-doc" not in pa
    assert "beta-doc" in pb and "alpha-doc" not in pb
    # B cannot delete A's link by guessing its id
    link_id = 1
    r = b.post(f"/app/links/{link_id}/delete",
               data={"csrf": csrf(b, "/app")})
    assert r.status_code == 404
    assert "alpha-doc" in a.get("/app").get_data(as_text=True)


def test_redirect_counts_and_meters_owner(make_client):
    a, b = make_client(), make_client()
    signup(a, "Alpha", "a@x.com")
    signup(b, "Beta", "b@x.com")
    add(a, "https://alpha.example/", "go-alpha")
    anon = make_client()
    for _ in range(3):
        r = anon.get("/go-alpha")
        assert r.status_code == 302
        assert r.headers["Location"] == "https://alpha.example/"
    ua = a.get("/api/usage").json
    ub = b.get("/api/usage").json
    assert ua["clicks"] == 3 and ua["redirects"] == 3
    assert ub["redirects"] == 0
    m = anon.get("/metrics").json
    by = {t["tenant"]: t for t in m["tenants"]}
    assert by["Alpha"]["redirects"] == 3 and by["Beta"]["redirects"] == 0


def test_rejects_bad_urls_and_reserved(make_client):
    c = make_client()
    signup(c, "Acme", "a@x.com")
    for bad in ("javascript:alert(1)", "ftp://x.com", "not a url"):
        assert "full http" in add(c, bad).get_data(as_text=True)
    assert "reserved" in add(c, "https://x.com", "health").get_data(as_text=True)
    add(c, "https://x.com", "taken")
    assert "taken" in add(c, "https://y.com", "taken").get_data(as_text=True)


def test_csrf_required(make_client):
    c = make_client()
    signup(c, "Acme", "a@x.com")
    assert c.post("/app/links", data={"url": "https://x.com"}).status_code == 400


def test_login_and_auth_wall(make_client):
    c = make_client()
    assert c.get("/app").status_code == 302
    signup(c, "Acme", "a@x.com")
    d = make_client()
    bad = d.post("/login", data={"csrf": csrf(d, "/login"),
                                 "email": "a@x.com", "password": "nope"})
    assert bad.status_code == 401
    ok = d.post("/login", data={"csrf": csrf(d, "/login"),
                                "email": "a@x.com", "password": "password123"})
    assert ok.status_code == 302


def test_metrics_token(make_client, monkeypatch):
    app = make_client.app
    app.config["METRICS_TOKEN"] = "s3"
    c = app.test_client()
    assert c.get("/metrics").status_code == 403
    assert c.get("/metrics", headers={"X-Metrics-Token": "s3"}).status_code == 200


def test_usage_contract(make_client):
    app = make_client.app
    app.config["USAGE_TOKEN"] = "u1"
    app.config["APP_NAME"] = "saas"
    a = make_client()
    signup(a, "Acme Corp", "a@x.com")
    add(a, "https://x.com", "go-acme")
    anon = make_client()
    assert anon.get("/usage").status_code == 401
    assert anon.get("/usage", headers={"X-Usage-Token": "no"}).status_code == 401

    def read():
        r = anon.get("/usage", headers={"X-Usage-Token": "u1"})
        assert r.status_code == 200 and r.json["app"] == "saas"
        return r.json["customers"]

    first = read()
    assert first[0]["id"] == "acme-corp-1"
    assert read() == first  # reading /usage or /health is never billed
    anon.get("/health")
    anon.get("/go-acme")
    assert read()[0]["requests"] == first[0]["requests"] + 1


def test_usage_closed_without_token_setting(make_client):
    make_client.app.config["USAGE_TOKEN"] = ""
    assert make_client().get("/usage").status_code == 401
