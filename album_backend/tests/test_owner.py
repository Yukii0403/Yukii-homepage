"""Exercise real callbacks and cookies, without connecting to GitHub or using real credentials."""
import base64
import hashlib
import os
from urllib.parse import parse_qs, urlsplit

import httpx
from PIL import Image
import pytest
from playwright.sync_api import expect, sync_playwright

from album_backend import auth
from album_backend.config import Settings


@pytest.fixture
def settings(tmp_path, database):
    return Settings(tmp_path / "private", database, github_client_id="album-test",
                    github_secret="test-only", github_owner_id=1234)


def test_identity_and_logout(live, monkeypatch):
    c, _ = live
    login = "/api/album/auth/github"
    posts = "/api/album/posts"
    assert "test-only" not in c.get("/admin").text
    assert c.post(login, headers={"Origin": "https://example.org"}).status_code == 403
    assert c.post(posts, headers={"X-Album-Role": "owner"}, files={"text": (None, "hi")}).status_code == 409
    assert c.get("/api/album/session").json() == {"owner": False}

    def start():
        response = c.post(login)
        assert response.status_code == 303
        params = parse_qs(urlsplit(response.headers["location"]).query)
        assert params["redirect_uri"] == [str(c.base_url).rstrip("/") + auth.CALLBACK]
        assert params["code_challenge_method"] == ["S256"]
        assert "scope" not in params
        return params

    account = 777

    def github(request):
        if request.url.host == "github.com":
            data = parse_qs(request.content.decode())
            verifier = data["code_verifier"][0]
            challenge = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).decode().rstrip("=")
            assert challenge == params["code_challenge"][0]
            return httpx.Response(200, json={"access_token": "test-token"})
        assert request.url.host == "api.github.com" and request.url.path == "/user"
        assert request.headers["Authorization"] == "Bearer test-token"
        return httpx.Response(200, json={"id": account, "login": "example-user"})

    client = httpx.AsyncClient
    monkeypatch.setattr(httpx, "AsyncClient", lambda **kw: client(transport=httpx.MockTransport(github), **kw))
    start()
    assert c.get(auth.CALLBACK, params={"code": "abc", "state": "wrong"}).status_code == 403
    params = start()
    assert c.get(auth.CALLBACK, params={"code": "abc", "state": params["state"][0]}).status_code == 403
    assert not c.get("/api/album/session").json()["owner"]
    account = 1234
    params = start()
    callback = {"state": params["state"][0], "code": "abc"}
    result = c.get(auth.CALLBACK, params=callback)
    assert result.status_code == 303 and result.headers["location"] == "/album.html#decorate"
    assert "HttpOnly" in result.headers["set-cookie"] and "test-token" not in result.headers["set-cookie"]
    assert c.get(auth.CALLBACK, params=callback).status_code == 403
    assert c.get("/api/album/session").json()["owner"]
    post = c.post(posts, files={"by": (None, "abc"), "text": (None, "hi")}).json()
    assert (post["by"], post["group"]) == ("Yukii", "owner")
    old = c.cookies.get("album_session")
    assert c.post("/api/album/auth/logout").status_code == 303
    c.cookies.set("album_session", old)
    assert not c.get("/api/album/session").json()["owner"]


def test_hidden_login_and_calendar_day(live, monkeypatch, tmp_path):
    c, _ = live
    origin = str(c.base_url).rstrip("/")

    async def verify(*args):
        return 1234

    monkeypatch.setattr(auth, "github_id", verify)

    redirect = auth.RedirectResponse

    def consent(url, status):
        # Simulate consent on the server so no browser request leaves loopback.
        if url.startswith("https://github.com/login/oauth/authorize?"):
            state = parse_qs(urlsplit(url).query)["state"][0]
            url = origin + auth.CALLBACK + "?code=test&state=" + state
        return redirect(url, status)

    monkeypatch.setattr(auth, "RedirectResponse", consent)
    with sync_playwright() as pw:
        browser = pw.chromium.launch(channel=os.getenv("ALBUM_TEST_BROWSER"),
                                     executable_path=os.getenv("ALBUM_TEST_EXECUTABLE"), headless=True)
        page = browser.new_page(timezone_id="America/New_York", viewport={"width": 360, "height": 800})
        page.goto(origin + "/admin")
        page.get_by_role("button", name="通过 GitHub 登录").click()
        expect(page.locator("#ownerMark")).to_be_visible()
        expect(page.locator("#nick")).to_have_value("Yukii")
        assert not page.locator("#nick").is_editable()
        expect(page.locator('a[href*="admin"]')).to_have_count(0)
        page.locator("#when").fill("2026-01-01")
        expect(page.locator("#clock")).to_have_value("")
        photo = tmp_path / "snow.png"
        Image.new("RGB", (96, 72), "lightblue").save(photo)
        page.locator("#file").set_input_files(photo)
        page.locator("#message").fill("新年快乐")
        page.locator("#save").click()
        expect(page.locator("#compose")).not_to_be_visible()
        page.locator("#fir").press("Enter")
        expect(page.locator(".byline .owner-flake")).to_have_count(1)
        page.locator(".read", has_text="新年快乐").click()
        expect(page.locator("#signature .owner-flake")).to_be_visible()
        expect(page.locator("#gallery img")).to_have_count(1)
        expect(page.locator("#meta")).to_have_text("January 1, 2026")
        page.locator("#back").click()
        page.locator(".read", has_text="Estella").click()
        expect(page.locator("#signature .owner-flake")).to_have_count(0)
        browser.close()


def test_no_default_owner(tmp_path):
    from types import SimpleNamespace
    assert Settings(tmp_path).github_owner_id == 0
    assert not auth.OwnerAuth(Settings(tmp_path, github_client_id="demo",
                                       github_secret="demo")).enabled(
        SimpleNamespace(base_url="http://localhost:8000/"))
