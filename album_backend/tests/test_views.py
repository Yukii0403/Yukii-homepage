"""Check the site icons and aggregate counts using only a temporary album."""
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta
from io import BytesIO

from PIL import Image
from sqlalchemy import text

from album_backend.auth import OwnerAuth
from album_backend.views import LOCAL, PAGES


def test_site_icons(live):
    c, _ = live
    for page in PAGES:
        url = "/" if page == "home" else f"/{page}.html"
        html = c.get(url).text
        assert 'href="assets/favicon.svg"' in html and f'data-page="{page}"' in html
        assert 'href="assets/icon-48.png"' in html and 'href="assets/icon-180.png"' in html
        assert 'property="og:' not in html and 'name="twitter:' not in html
        assert c.get(f"/assets/share/{page}.jpg").status_code == 404
    assert c.get("/views.js").status_code == c.get("/assets/favicon.svg").status_code == 200
    for size in (48, 180):
        png = c.get(f"/assets/icon-{size}.png")
        assert Image.open(BytesIO(png.content)).size == (size, size)


def test_daily_counts(live, monkeypatch):
    c, store = live
    endpoint = "/api/album/views/"
    assert c.post(endpoint + "invalid").status_code == 404
    assert c.post(endpoint + "blog", headers={"Origin": "https://other.test"}).status_code == 403
    assert c.get(endpoint + "blog").status_code != 200
    with ThreadPoolExecutor(max_workers=4) as pool:
        results = list(pool.map(lambda _: c.post(endpoint + "blog"), range(8)))
    assert all(r.status_code == 204 and not r.content for r in results)
    today = datetime.now(LOCAL).date()
    with store.engine.begin() as db:
        assert db.execute(text("SELECT * FROM page_views")).all() == [(str(today), "blog", 8)]
        for days, views in [(6, 3), (7, 2)]:
            db.execute(text("INSERT INTO page_views VALUES (:day, 'blog', :views)"),
                       {"day": str(today - timedelta(days=days)), "views": views})
    monkeypatch.setattr(OwnerAuth, "enabled", lambda *_: True)
    assert "访问统计" not in c.get("/admin").text
    monkeypatch.setattr(OwnerAuth, "is_owner", lambda *_: True)
    res = c.get("/admin")
    assert "no-store" in res.headers["Cache-Control"]
    assert 'Blog</th><td>8</td><td>11</td><td>13</td>' in res.text
    assert '合计</th><td>8</td><td>11</td><td>13</td>' in res.text
    for _ in range(52):
        assert c.post(endpoint + "home").status_code == 204
    assert c.post(endpoint + "home").status_code == 429
    assert c.post("/api/album/posts").status_code == 415  # independent posting budget


def test_music_shell_counts_the_visible_page(live):
    import os
    from playwright.sync_api import sync_playwright

    c, store = live
    origin = str(c.base_url).rstrip("/")
    with sync_playwright() as pw:
        browser = pw.chromium.launch(channel=os.getenv("ALBUM_TEST_BROWSER"),
                                     executable_path=os.getenv("ALBUM_TEST_EXECUTABLE"), headless=True)
        p = browser.new_page()
        p.set_default_timeout(5000)
        seen = []
        p.on("request", lambda req: seen.append(req) if "/api/album/views/" in req.url else None)
        with p.expect_response(origin + "/api/album/views/blog") as visit:
            p.goto(origin + "/#blog")
        assert visit.value.status == 204
        frame = p.frame_locator("#reading iframe")
        with p.expect_response(origin + "/api/album/views/album"):
            frame.locator('nav a[href="album.html"]').click()
        with p.expect_response(origin + "/api/album/views/home"):
            frame.locator(".plaza-home-link").click()
        assert [r.url.rsplit("/", 1)[-1] for r in seen] == ["blog", "album", "home"]
        assert all(not r.post_data and "cookie" not in r.all_headers() for r in seen)
        with store.engine.connect() as db:
            assert db.scalar(text("SELECT SUM(views) FROM page_views")) == 3
        browser.close()
