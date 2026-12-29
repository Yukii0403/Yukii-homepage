import json
import os
import socket
import subprocess
import sys
import time
from contextlib import contextmanager

import httpx
import pytest
from PIL import Image
from playwright.sync_api import expect, sync_playwright

from album_backend.config import ROOT


@contextmanager
def backend(port, env):
    proc = subprocess.Popen([sys.executable, "-m", "album_backend", "serve", "--port", str(port)],
                            cwd=ROOT, env=env, stdout=subprocess.DEVNULL)
    try:
        with httpx.Client(base_url=env["ALBUM_ORIGINS"], trust_env=False) as c:
            for _ in range(150):
                assert proc.poll() is None
                try:
                    if c.get("/api/album/tree").status_code == 200:
                        break
                except httpx.TransportError:
                    pass
                time.sleep(.1)
            else:
                pytest.fail("Album did not start")
            yield c
    finally:
        proc.terminate()
        proc.wait(timeout=10)
        # On Windows the venv launcher can exit just before its Python child.
        for _ in range(100):
            with socket.socket() as probe:
                probe.settimeout(.25)
                if probe.connect_ex(("127.0.0.1", port)) != 0:
                    break
            time.sleep(.1)
        else:
            pytest.fail("Previous Album process is still listening")


def test_two_contexts_and_restart(settings, tmp_path):
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]
    origin = f"http://127.0.0.1:{port}"
    env = dict(os.environ, ALBUM_DATA=str(settings.data), ALBUM_DATABASE_URL=settings.database,
               ALBUM_ORIGINS=origin, ALBUM_WRITES_PER_MINUTE="50", PYTHONUTF8="1")
    files = []
    for i, color in enumerate(("red", "blue")):
        path = tmp_path / f"test{i}.png"
        Image.new("RGB", (90 + i, 74), color).save(path)
        files.append(path)

    def cli(*args):
        return subprocess.check_output([sys.executable, "-m", "album_backend", *args],
                                       cwd=ROOT, env=env, encoding="utf8")

    def visit(page):
        page.goto(origin + "/album.html")
        page.wait_for_selector(".gem")

    cli("migrate")
    with sync_playwright() as pw:
        browser = pw.chromium.launch(channel=os.getenv("ALBUM_TEST_BROWSER"),
                                     executable_path=os.getenv("ALBUM_TEST_EXECUTABLE"), headless=True)
        a = browser.new_context(timezone_id="America/New_York", reduced_motion="reduce").new_page()
        b = browser.new_context(timezone_id="Asia/Singapore", reduced_motion="reduce").new_page()
        errors = []
        for page in (a, b):
            page.set_default_timeout(8000)
            page.on("pageerror", lambda exc: errors.append(str(exc)))
        with backend(port, env) as client:
            visit(a)
            visit(b)
            a.evaluate("""() => new Promise(resolve => {
              const r=indexedDB.open('YukiiWinterPlaza',1);
              r.onupgradeneeded=()=>r.result.createObjectStore('posts',{autoIncrement:true});
              r.onsuccess=()=>{const tx=r.result.transaction('posts','readwrite');
                tx.objectStore('posts').add({text:'local-only'});tx.oncomplete=()=>resolve(true)};
            })""")
            a.reload()
            a.locator("#fir").press("Enter")
            expect(a.locator("#grid .quote")).to_have_count(1)
            a.locator("#grid .quote .read").click()
            expect(a.locator("#signature")).to_contain_text("Estella")
            expect(a.locator("#bodyText")).to_have_text("愿你在每一个冬天，都有一首舍不得切掉的歌。")
            a.locator("#back").click()
            a.locator("[data-add]").click()
            a.locator("#nick").fill("  Yukii  ")
            a.locator("#message").fill("<b>snow</b>\nLine two")
            a.locator("#when").fill("2026-12-20")
            a.locator("#clock").fill("10:15")
            a.locator("#file").set_input_files(files)
            a.locator(".choice").nth(1).locator("button").first.click()
            assert client.get("/api/album/posts").json()["items"] == []
            a.context.set_offline(True)
            a.locator("#save").click()
            expect(a.locator("#err")).to_contain_text("重试")
            expect(a.locator("#nick")).to_have_value("  Yukii  ")
            expect(a.locator("#when")).to_have_value("2026-12-20")
            expect(a.locator("#clock")).to_have_value("10:15")
            expect(a.locator("#message")).to_have_value("<b>snow</b>\nLine two")
            expect(a.locator(".choice")).to_have_count(2)
            expect(a.locator(".choice").nth(1).locator("button").first).to_have_attribute("aria-pressed", "true")
            a.context.set_offline(False)
            assert client.get("/api/album/posts").json()["items"] == []

            # Leave Chromium's multipart encoding intact. Drop only the saved response.
            a.evaluate("""() => {
                const original = window.fetch;
                window.fetch = async (...args) => {
                    window.fetch = original;
                    const response = await original(...args);
                    await response.arrayBuffer();
                    throw new TypeError('lost response');
                };
            }""")
            with a.expect_response(lambda r: r.request.method == "POST") as attempt:
                a.locator("#save").click()
            assert attempt.value.status == 201
            expect(a.locator("#err")).to_contain_text("重试")
            a.locator("#save").click()
            expect(a.locator("#compose")).not_to_be_visible()
            expect(a.locator("#main .pin")).to_have_count(1)
            expect(a.locator("#main .pin")).to_have_attribute("aria-label", "照片 · Yukii · 2026.12.20 10:15")
            assert a.evaluate("""() => new Promise(resolve => {
              const r=indexedDB.open('YukiiWinterPlaza',1);
              r.onsuccess=()=>{const q=r.result.transaction('posts').objectStore('posts').getAll();
              q.onsuccess=()=>resolve(q.result)};
            })""") == [{"text": "local-only"}]
            rows = client.get("/api/album/posts").json()["items"]
            assert len(rows) == 1 and rows[0]["group"] == "guest"
            row = rows[0]
            assert row["displayAt"] == "2026-12-20T15:15:00.000000Z"
            b.reload()
            expect(b.locator(".pin")).to_have_attribute("aria-label", "照片 · Yukii · 2026.12.20 23:15")
            b.locator(".pin").click()
            expect(b.locator("#gallery img")).to_have_count(2)
            b.locator("#gallery button").nth(1).click()
            expect(b.locator("#zoom span")).to_have_text("2 / 2")
            expect(b.locator("#bodyText")).to_have_text("<b>snow</b>\nLine two")
            expect(b.locator("#bodyText b")).to_have_count(0)
            b.wait_for_function("document.querySelectorAll('#gallery img')[1].naturalWidth===91")
            b.keyboard.press("ArrowLeft")
            expect(b.locator("#zoom span")).to_have_text("1 / 2")
            b.locator("#zoom .back").click()
            b.locator("#back").click()
            b.locator("#fir").press("Enter")
            b.locator('[data-group="owner"]').click()
            expect(b.locator("#grid")).to_have_text("这一组还没有动态。")
            b.locator('[data-group="guest"]').click()
            expect(b.locator(".entry")).to_have_count(2)
            expect(b.locator(".byline .owner-flake")).to_have_count(0)
            expect(b.locator(".month-head h2")).to_have_text("December2026")
            expect(b.locator(".entry .read > img")).to_have_attribute("src", row["preview"])
            b.locator(".flip [aria-label=上一张]").click()
            expect(b.locator(".entry .read > img")).to_have_attribute("src", row["photos"][0])
        with backend(port, env) as client:
            b.reload()
            b.locator(".pin").click()
            expect(b.locator("#gallery img")).to_have_count(2)
            b.locator("#gallery button").nth(1).click()
            expect(b.locator("#zoom span")).to_have_text("2 / 2")
            b.wait_for_function("document.querySelectorAll('#gallery img')[1].naturalWidth===91")
            assert client.get(row["preview"]).status_code == 200
            cli("hide", row["id"])
            assert client.get(row["preview"]).status_code == 404
            cli("restore", row["id"])
            assert client.get(row["preview"]).status_code == 200
            owner = json.loads(cli("publish", "--text", "owner test", "--photo", str(files[0])))
            assert owner["group"] == "owner"
            cli("delete", owner["id"])
            assert client.get(owner["preview"]).status_code == 404
            for i in range(24):
                r = client.post("/api/album/posts", headers={"Origin": origin},
                                files={"text": (None, f"note-{i}")})
                assert r.status_code == 201
            b.reload()
            expect(b.locator(".pin")).to_have_count(6)
            b.locator(".pin").first.click()
            expect(b.locator("#bodyText")).to_have_text("note-23")
            expect(b.locator("#gallery")).not_to_be_visible()
            b.locator("#back").click()
            b.locator("#fir").press("Enter")
            expect(b.locator(".entry")).to_have_count(24)
            b.locator(".entry").last.scroll_into_view_if_needed()
            expect(b.locator(".entry")).to_have_count(26)
            expect(b.locator(".byline", has_text="Estella")).to_have_count(1)
            expect(b.locator(".entry .read > img")).to_have_attribute("src", row["preview"])
            b.route("**/api/album/posts?*", lambda route: route.abort(), times=1)
            b.locator('[data-group="owner"]').click()
            expect(b.locator("#grid")).to_contain_text("加载失败")
            assert not errors
        browser.close()


def test_album_blog_album_navigation():
    # Start with the home music shell active. Inner pages must keep its hash in sync.
    with sync_playwright() as pw:
        browser = pw.chromium.launch(channel=os.getenv("ALBUM_TEST_BROWSER"),
                                     executable_path=os.getenv("ALBUM_TEST_EXECUTABLE"), headless=True)
        page = browser.new_page(reduced_motion="reduce")
        page.goto((ROOT / "index.html").as_uri() + "#album")
        frame = page.frame_locator("#reading iframe")
        for _ in range(2):
            frame.locator("#fir").press("Enter")
            frame.locator('#wall a[href="blog.html"]').click()
            expect(page).to_have_url((ROOT / "index.html").as_uri() + "#blog")
            frame.locator('nav a[href="album.html"]').click()
            expect(page).to_have_url((ROOT / "index.html").as_uri() + "#album")
            expect(frame.locator("#fir")).to_be_visible()
            expect(frame.locator("#feedback")).to_be_hidden()
        browser.close()
