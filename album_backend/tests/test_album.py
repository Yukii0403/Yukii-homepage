from dataclasses import replace
from datetime import UTC, datetime
from io import BytesIO
import shutil

from PIL import Image
from sqlalchemy import text

from album_backend.config import BODY_LIMIT, FILE_LIMIT
from album_backend.store import Store, detail

API = "/api/album"
POSTS = API + "/posts"


def pic(fmt="PNG", size=(32, 24), orientation=1):
    f = BytesIO()
    exif = Image.Exif()
    exif[274] = orientation
    exif[315] = "private author"
    Image.new("RGB", size, "navy").save(f, fmt, exif=exif)
    return f.getvalue()


def send(client, photos=(), key=None, **fields):
    data = [(k, (None, str(v))) for k, v in fields.items()]
    data.extend(("photos", ("raw.jpg", p, "image/jpeg")) for p in photos)
    headers = {"Idempotency-Key": key} if key else {}
    return client.post(POSTS, files=data, headers=headers)


def items(client, query=""):
    return client.get(POSTS + query).json()["items"]


def saved(response):
    assert response.status_code == 201, response.text
    return response.json()


def test_limits_and_public_identity(live):
    c, store = live
    assert items(c) == [] and c.get(API + "/tree").json()["items"] == []
    assert c.get(API + "/random").json() is None
    for fields in [dict(by="Yukii"), dict(text=" \n\t"), dict(displayAt="2027-01-01T00:00Z"),
                   dict(text="x", by="字"*21), dict(text="x"*321), dict(text="x", coverIndex=0)]:
        assert send(c, **fields).status_code == 422
    p = saved(send(c, by="  Yukii  ", text="<script>\n换行", owner=True, group="owner", createdAt="tomorrow"))
    assert p["by"] == "Yukii" and p["group"] == "guest" and p["text"] == "<script>\n换行"
    assert p["photos"] == [] and p["preview"] is p["coverIndex"] is None
    assert p["createdAt"] == p["displayAt"] and p["createdAt"].endswith("Z")
    assert saved(send(c, text="字"*320, by=" "+"字"*20))["by"] == "字"*20
    assert saved(send(c, text="a", by=" "))["by"] == "匿名访客"
    assert items(c, "?group=owner") == []
    assert len(items(c, "?group=guest")) == 3
    assert c.post(POSTS + "/" + p["id"] + "/hide").status_code in (404, 405)


def test_dates_and_tree(live):
    c, store = live
    for value in ["2026-12-20T12:00", "2026-02-29T00:00Z", "bad", "0001-01-01T01:00+08:00"]:
        assert send(c, text="1", displayAt=value).status_code == 422
    p = saved(send(c, text="future", displayAt="2099-12-20T00:15+08:00"))
    assert p["displayAt"] == "2099-12-19T16:15:00.000000Z"
    assert datetime.fromisoformat(p["createdAt"]) <= datetime.now(UTC)
    for i in range(7):
        latest = saved(send(c, text=str(i), displayAt="2000-01-01T00:00Z"))
    assert items(c)[:2] == [p, latest]
    tree = c.get(API + "/tree").json()["items"]
    assert len(tree) == 6 and tree[0] == latest


def test_order_and_transforms(live):
    c, store = live
    photos = [pic("JPEG", (2400, 1200), 6), pic("PNG", (30, 20)), pic("WEBP", (300, 400))]
    p = saved(send(c, photos, coverIndex=1, text="雪"*320))
    assert p["coverIndex"] == 1
    row = items(c)[0]
    assert row["preview"] == row["photos"][1] == p["preview"]
    assert row["photoCount"] == 3 and len(row["text"]) == 96
    assert all(x.endswith("/preview") for x in row["photos"])
    assert c.get(POSTS + "/" + p["id"]).json() == p
    assert len(p["text"]) == 320
    for i, expected in enumerate([(960, 1920), (30, 20), (300, 400)]):
        meta = row["sizes"][i]
        for url, size in [(p["photos"][i], expected), (row["photos"][i], (320, 640) if not i else expected)]:
            response = c.get(url)
            assert "no-store" in response.headers["cache-control"]
            with Image.open(BytesIO(response.content)) as img:
                assert img.size == size and img.format == "WEBP" and not img.getexif()
        assert (meta["width"], meta["height"]) == expected
    assert len(list(store.media.rglob("*.webp"))) == 6
    assert saved(send(c, [pic()]))["coverIndex"] == 0


def test_full_six_and_request_limits(live):
    c, store = live
    img = pic().ljust(FILE_LIMIT, b"\0")
    assert saved(send(c, [img]*6, coverIndex=5))["photoCount"] == 6
    assert send(c, [img+b"a"]).status_code == 413
    assert send(c, [pic()]*7).status_code == 422
    headers = {"Content-Type": "multipart/form-data; boundary=a"}
    def chunks():
        yield b'--a\r\nContent-Disposition: form-data; name="photos"; filename="i"\r\n\r\n'
        for _ in range(62):
            yield b"j"*1048576
    assert c.post(POSTS, content=chunks(), headers=headers).status_code == 413
    assert c.post(POSTS, content=b"x"*(BODY_LIMIT+1), headers=headers).status_code == 413
    assert len(items(c)) == 1


def test_bad_uploads_cleanup(live, monkeypatch):
    c, store = live
    for value in [-1, 1, "x", "0.5"]:
        assert send(c, [pic()], coverIndex=value).status_code == 422
    for invalid in [b"fake jpg", pic("GIF"), pic("JPEG")[:60]]:
        assert send(c, [pic(), invalid]).status_code == 422
    store.cfg = replace(store.cfg, pixels=100)
    assert send(c, [pic()]).status_code == 422
    store.cfg = replace(store.cfg, pixels=1000, quota=1)
    assert send(c, [pic()]).status_code == 507
    store.cfg = replace(store.cfg, quota=100000)
    def fail(*args, **kwargs):
        raise OSError("test")
    monkeypatch.setattr("album_backend.store.detail", fail)
    assert send(c, [pic()]).status_code == 503
    assert not list(store.media.iterdir()) and not list(store.cfg.data.glob("stage-*"))
    assert items(c) == []


def test_idempotency(live):
    c, store = live
    p = saved(send(c, [pic()], key="retry"))
    assert saved(send(c, [pic()], key="retry")) == p
    assert send(c, [pic()], text="other", key="retry").status_code == 409
    assert len(items(c)) == 1 and len(list(store.media.iterdir())) == 1
    store.moderate("hide", p["id"])
    assert send(c, [pic()], key="retry").status_code == 404


def test_pagination_and_random(live):
    c, store = live
    for i in range(9):
        store.publish(dict(text=str(i)), [], owner=i % 2 == 0)
    with store.engine.begin() as conn:
        conn.execute(text("UPDATE posts SET created_at='2026-01-01T00:00:00.000000Z', display_at='2026-01-01T00:00:00.000000Z'"))
    original = [p["id"] for p in items(c)]
    assert original == sorted(original, reverse=True)
    page = c.get(POSTS + "?limit=3").json()
    ids = [p["id"] for p in page["items"]]
    saved(send(c, text="new"))
    while page["nextCursor"]:
        page = c.get(POSTS, params={"cursor": page["nextCursor"], "limit": 3}).json()
        ids.extend(p["id"] for p in page["items"])
    assert ids == original
    assert c.get(POSTS + "?cursor=bad").status_code == 422
    assert len(items(c, "?group=owner")) == 5
    last = original[0]
    for _ in range(15):
        new = c.get(API + "/random?exclude=" + last).json()["id"]
        assert new != last
        last = new


def test_moderation(live):
    c, store = live
    store.migrate()
    p = store.publish(dict(by="Yukii"), [BytesIO(pic())], owner=True)
    assert items(c, "?group=owner")[0]["group"] == "owner"
    assert c.get(API + "/random?exclude=" + p["id"]).json() == p
    note = saved(send(c, text="new note"))
    assert [r["id"] for r in c.get(API + "/tree").json()["items"]] == [note["id"], p["id"]]
    urls = [p["preview"], p["photos"][0], POSTS + "/" + p["id"]]
    for action, status in [("hide", 404), ("restore", 200), ("delete", 404)]:
        store.moderate(action, p["id"])
        for url in urls:
            assert c.get(url).status_code == status
        if status == 404:
            assert items(c) == [note] and c.get(API + "/random").json() == note
            assert c.get(API + "/tree").json()["items"] == [note]
    assert not list(store.media.iterdir())
    with store.engine.connect() as conn:
        assert conn.scalar(text("SELECT COUNT(*) FROM photos")) == 0


def test_origin_and_static(live):
    c, store = live
    for path in ["/.env", "/.env.example", "/.album-private/legacy-samples.js", "/album_backend/api.py",
                 "/.album-data/album.sqlite3", "/.album-venv/pyvenv.cfg"]:
        assert c.get(path).status_code == 404
    for origin in ["https://other.test", "null", ""]:
        assert c.post(POSTS, headers={"Origin": origin}).status_code == 403
    assert c.post(POSTS, content=b"not multipart").status_code == 415
    raw = b'--a\r\nContent-Disposition: form-data; name="text"\r\n\r\nhi\r\n--a\r\n'
    assert c.post(POSTS, content=raw, headers={"Content-Type": "multipart/form-data; boundary=a"}).status_code == 422
    assert not items(c)


def test_rate_limit(live):
    c, store = live
    for _ in range(200):
        assert c.post(POSTS).status_code == 415
    assert send(c, text="too fast").status_code == 429


def test_offline_sqlite_restore(tmp_path):
    from album_backend.config import Settings
    cfg = Settings(tmp_path / "source")
    store = Store(cfg)
    store.migrate()
    original = store.publish({"text": "backup"}, [BytesIO(pic())])
    hidden = store.publish({"text": "hidden"}, [])
    store.moderate("hide", hidden["id"])
    store.engine.dispose()
    destination = tmp_path / "restored"
    shutil.copytree(cfg.data, destination)
    restored = Store(replace(cfg, data=destination))
    restored.migrate()
    try:
        with restored.engine.connect() as conn:
            assert detail(conn, original["id"]) == original
        assert len(restored.page("all", 10, "")["items"]) == 1
        restored.moderate("restore", hidden["id"])
        assert len(restored.page("all", 10, "")["items"]) == 2
        for path in [original["preview"], *original["photos"]]:
            ident, kind = path.split("/")[-2:]
            with Image.open(restored.media / original["id"] / f"{ident}-{kind}.webp") as img:
                img.load()
                assert img.size == (32, 24)
    finally:
        restored.engine.dispose()


def test_calendar_and_wall_cursor(live):
    c, _ = live
    assert send(c, text="invalid", displayAt="2026-02-29").status_code == 422
    day = saved(send(c, text="day", displayAt="2026-02-28"))
    assert day["displayDay"] == "2026-02-28"
    old = saved(send(c, text="old", displayAt="2025-12-24"))
    timed = saved(send(c, text="timed", displayAt="2026-02-28T10:05+08:00"))
    same_day = saved(send(c, text="day 2", displayAt="2026-02-28"))
    page = c.get(POSTS + "?limit=2").json()
    assert page["items"] == [timed, same_day]
    assert c.get(POSTS, params={"cursor": page["nextCursor"]}).json()["items"] == [day, old]


def test_homepage_and_static_routes(live):
    client, _ = live
    home = client.get("/")
    assert home.status_code == 200 and home.headers["content-type"].startswith("text/html")
    assert home.content == client.get("/index.html").content == client.get("/?path=blog.html").content
    for page in ("about.html", "blog.html", "album.html"):
        assert client.get("/" + page).status_code == 200
    assert client.get("/album_backend/api.py").status_code == 404
