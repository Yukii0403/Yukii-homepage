import asyncio
import time
from collections import defaultdict, deque
from contextlib import asynccontextmanager
from typing import Literal

from fastapi import FastAPI, HTTPException, Path, Query, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import FileResponse, JSONResponse
from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError
from starlette.concurrency import run_in_threadpool
from starlette.datastructures import UploadFile
from starlette.formparsers import MultiPartException, MultiPartParser

from .views import PAGES, count_view
from .auth import OwnerAuth, same_origin
from .config import BODY_LIMIT, FILE_LIMIT, ROOT, Settings
from .images import check_space
from .store import ID, Store, detail


class UploadParser(MultiPartParser):
    complete = False

    def on_part_begin(self):
        super().on_part_begin()
        self.part_bytes = self.header_bytes = 0

    def header(self, size):
        self.header_bytes += size
        if self.header_bytes > 8192:
            raise MultiPartException("headers too long")

    def on_header_field(self, data, start, end):
        self.header(end - start)
        super().on_header_field(data, start, end)

    def on_header_value(self, data, start, end):
        self.header(end - start)
        super().on_header_value(data, start, end)

    def on_part_data(self, data, start, end):
        self.part_bytes += end - start
        if self.part_bytes > FILE_LIMIT:
            raise HTTPException(413, "每张照片不能超过 10 MiB。")
        super().on_part_data(data, start, end)

    def on_end(self):
        self.complete = True


async def bounded(request):
    size = 0
    async for chunk in request.stream():
        size += len(chunk)
        if size > BODY_LIMIT:
            raise HTTPException(413, "上传总量超过 61 MiB。")
        yield chunk


class RateLimit:
    def __init__(self, maximum):
        self.maximum = maximum
        self.clients = defaultdict(deque)
        self.sweep = 0

    def check(self, ip):
        now = time.monotonic()
        if now >= self.sweep:
            self.sweep = now + 60
            for addr, times in list(self.clients.items()):
                if not times or times[-1] <= now - 60:
                    del self.clients[addr]
        times = self.clients[ip]
        while times and times[0] <= now - 60:
            times.popleft()
        if len(times) >= self.maximum:
            raise HTTPException(429, "提交太频繁，请一分钟后再试。")
        times.append(now)


async def upload(request, store, owner):
    headers = request.headers
    if headers.get("content-type", "").split(";")[0].lower() != "multipart/form-data":
        raise HTTPException(415, "请用照片表单提交。")
    length = headers.get("content-length")
    if length and (not length.isdecimal() or len(length) > 12 or int(length) > BODY_LIMIT):
        raise HTTPException(413, "上传总量超过 61 MiB。")
    check_space(store.cfg, int(length) if length else BODY_LIMIT)
    parser = UploadParser(headers, bounded(request), max_files=6, max_fields=12, max_part_size=4096)
    try:
        try:
            async with asyncio.timeout(120):
                form = await parser.parse()
        except TimeoutError:
            raise HTTPException(408, "上传超时，请重试。")
        except (MultiPartException, ValueError, KeyError):
            raise HTTPException(422, "上传表单无效，每条最多 6 张照片。")
        if not parser.complete:
            raise HTTPException(422, "上传不完整，请重试。")
        fields, streams = {}, []
        for name, value in form.multi_items():
            if name == "photos" and isinstance(value, UploadFile):
                streams.append(value.file)
            elif isinstance(value, UploadFile) or name == "photos" or name in fields:
                raise HTTPException(422, "上传字段错误，请检查照片和表单。")
            elif name in ("by", "text", "displayAt", "coverIndex"):
                fields[name] = value
        if owner:
            fields["by"] = "Yukii"
        return await run_in_threadpool(store.publish, fields, streams, headers.get("idempotency-key"), owner=owner)
    finally:
        # Includes partial files if the final multipart boundary never arrived.
        for f in parser._files_to_close_on_error:
            f.close()


def create_app(cfg=None):
    cfg = cfg or Settings.load()
    store = Store(cfg)
    limiter = RateLimit(cfg.rate)
    view_limit = RateLimit(60)
    gate = asyncio.Lock()

    @asynccontextmanager
    async def lifespan(app):
        store.migrate()
        try:
            yield
        finally:
            store.engine.dispose()

    app = FastAPI(lifespan=lifespan, docs_url=None, redoc_url=None, openapi_url=None)
    app.state.store = store
    auth = OwnerAuth(cfg)
    auth.install(app, RateLimit(10))

    @app.middleware("http")
    async def cache(request, call_next):
        response = await call_next(request)
        response.headers["X-Content-Type-Options"] = "nosniff"
        if request.url.path.startswith("/api/") or request.url.path == "/admin":
            response.headers["Referrer-Policy"] = "same-origin" if request.url.path == "/admin" else "no-referrer"
            response.headers["X-Frame-Options"] = "DENY"
            response.headers["X-Robots-Tag"] = "noindex"
            response.headers["Cache-Control"] = "private, no-store"
        return response

    @app.exception_handler(RequestValidationError)
    async def invalid(request, exc):
        return JSONResponse({"detail": "请求参数不正确。"}, 422)

    @app.exception_handler(SQLAlchemyError)
    @app.exception_handler(OSError)
    async def unavailable(request, exc):
        return JSONResponse({"detail": "相册存储暂时不可用，请稍后重试。"}, 503)

    @app.post("/api/album/views/{page}", status_code=204)
    async def visit(page: str, request: Request):
        same_origin(request, cfg)
        if page not in PAGES:
            raise HTTPException(404, "页面不存在。")
        view_limit.check(request.client.host if request.client else "local")
        await run_in_threadpool(count_view, store.engine, page)

    @app.post("/api/album/posts", status_code=201)
    async def submit(request: Request):
        same_origin(request, cfg)
        owner = auth.is_owner(request)
        expected = request.headers.get("x-album-role")
        if expected is not None and expected != ("owner" if owner else "guest"):
            raise HTTPException(409, "登录状态已变化，请确认署名后重新发布。")
        limiter.check(request.client.host if request.client else "local")
        if gate.locked():
            raise HTTPException(503, "正在处理其他照片，请稍后重试。")
        async with gate:
            return await upload(request, store, owner)

    @app.get("/api/album/posts")
    def page(group: Literal["all", "owner", "guest"] = "all",
             limit: int = Query(24, ge=1, le=60), cursor: str = Query("", max_length=88)):
        return store.page(group, limit, cursor)

    @app.get("/api/album/tree")
    def tree():
        return store.tree()

    @app.get("/api/album/random")
    def random(exclude: str | None = Query(None, pattern=f"^{ID}$")):
        return store.random(exclude)

    @app.get("/api/album/posts/{post_id}")
    def post(post_id: str = Path(pattern=f"^{ID}$")):
        with store.engine.connect() as conn:
            return detail(conn, post_id)

    @app.get("/api/album/images/{photo_id}/{kind}")
    def image(kind: Literal["display", "preview"], photo_id: str = Path(pattern=f"^{ID}$")):
        with store.engine.connect() as conn:
            row = conn.execute(text("""SELECT photos.id, post_id FROM photos
                JOIN posts ON posts.id=photos.post_id WHERE photos.id=:id AND hidden=0"""),
                {"id": photo_id}).first()
        if row:
            file = store.media / row.post_id / f"{row.id}-{kind}.webp"
            if file.is_file():
                return FileResponse(file, media_type="image/webp")
        raise HTTPException(404, "照片不存在或已隐藏。")

    # Only serve existing website resources. Never mount the whole project or data directory.
    static = {"views.js", "index.html", "album.html", "about.html", "blog.html", "album-data.js",
              "album-journal/journal.css", "album-journal/journal.js",
              "style.css", "about.css", "header.css", "music.css", "pages.css", "winter.css",
              "inside.js", "music.js", "playlist.js", "quotes.js", "winter.js"}
    static.update(p.relative_to(ROOT).as_posix() for p in (ROOT / "assets").rglob("*")
                  if p.is_file() and p.suffix.lower() in {".png", ".webp", ".svg", ".mp3"}
                  and p.resolve().is_relative_to(ROOT / "assets")
                  and not p.resolve().is_relative_to(cfg.data.resolve()))

    @app.get("/")
    def home():
        return FileResponse(ROOT / "index.html")

    @app.get("/{path:path}")
    def website(path: str):
        if path not in static or not (ROOT / path).is_file():
            raise HTTPException(404, "页面不存在。")
        return FileResponse(ROOT / path)

    return app
