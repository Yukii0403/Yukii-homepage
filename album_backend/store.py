import re
import shutil
from datetime import UTC, datetime
from pathlib import Path
from tempfile import TemporaryDirectory
from uuid import uuid4

from fastapi import HTTPException
from sqlalchemy import URL, create_engine, event, text

from . import images

ID = r"[0-9a-f]{32}"
ORDER = " ORDER BY created_at DESC, id DESC"
WALL_ORDER = " ORDER BY display_at DESC, created_at DESC, id DESC"


def utc(d):
    return d.astimezone(UTC).isoformat(timespec="microseconds").replace("+00:00", "Z")


def display_time(value):
    if not value:
        return None
    try:
        if not re.fullmatch(r"\d{4}-\d\d-\d\dT\d\d:\d\d(?::\d\d(?:\.\d{1,6})?)?(?:Z|[+-]\d\d:[0-5]\d)", value):
            raise ValueError
        return utc(datetime.fromisoformat(value))
    except (ValueError, OverflowError):
        raise HTTPException(422, "请提供有效日期或含时区的日期时间。")


def validate(fields, count):
    author = fields.get("by", "").strip() or "匿名访客"
    body = fields.get("text", "").replace("\r\n", "\n").replace("\r", "\n")
    if len(author) > 20 or len(body) > 320 or "\0" in author + body:
        raise HTTPException(422, "署名最多 20 字，留言最多 320 字，不能包含空字符。")
    if count > 6:
        raise HTTPException(422, "每条最多 6 张。")
    if not count and not body.strip():
        raise HTTPException(422, "写一句话，或选一张照片吧。")
    cover = fields.get("coverIndex", "")
    if cover and (not re.fullmatch("[0-5]", cover) or int(cover) >= count):
        raise HTTPException(422, "封面序号无效，请重新选择。")
    value = fields.get("displayAt") or ""
    day = value if re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}", value) else None
    # A day belongs to the album calendar (UTC+8), regardless of the viewer's zone.
    display = display_time(day + "T00:00+08:00" if day else value)
    return author, body, display, int(cover or 0) if count else None, day


def public_post(row, photos, full):
    urls = [f"/api/album/images/{p.id}" for p in photos]
    cover = row.cover_index
    body = row.body
    return dict(
        id=row.id, by=row.author, group=row.role, createdAt=row.created_at,
        displayAt=row.display_at, displayDay=row.display_day, date=row.display_at, coverIndex=cover,
        text=body if full or len(body) <= 96 else body[:95] + "…",
        photoCount=len(urls), preview=urls[cover] + "/preview" if urls else None,
        photos=[url + ("/display" if full else "/preview") for url in urls],
        sizes=[dict(width=p.width, height=p.height, previewWidth=p.thumb_width,
                    previewHeight=p.thumb_height) for p in photos],
    )


def hydrate(conn, rows, full=False):
    if not rows:
        return []
    keys = {f"p{i}": row.id for i, row in enumerate(rows)}
    placeholders = ",".join(":" + k for k in keys)
    photos = {row.id: [] for row in rows}
    for p in conn.execute(text(f"SELECT * FROM photos WHERE post_id IN ({placeholders}) ORDER BY position"), keys):
        photos[p.post_id].append(p)
    return [public_post(r, photos[r.id], full) for r in rows]


def detail(conn, post_id):
    row = conn.execute(text("SELECT * FROM posts WHERE hidden=0 AND id=:id"), {"id": post_id}).first()
    if row is None:
        raise HTTPException(404, "动态不存在或已隐藏。")
    return hydrate(conn, [row], True)[0]


def lock(conn):
    conn.execute(text("UPDATE album_lock SET id=1 WHERE id=1"))


class Store:
    def __init__(self, cfg):
        self.cfg = cfg
        self.media = cfg.data / "media"
        self.media.mkdir(mode=0o700, parents=True, exist_ok=True)
        url = cfg.database or URL.create("sqlite", database=str(cfg.data / "album.sqlite3"))
        if cfg.database.startswith("postgresql://"):
            url = cfg.database.replace("postgresql://", "postgresql+psycopg://", 1)
        self.engine = create_engine(url, pool_pre_ping=True, pool_size=3, max_overflow=2,
                                    hide_parameters=True)
        if self.engine.dialect.name == "sqlite":
            @event.listens_for(self.engine, "connect")
            def sqlite_options(db, _):
                db.execute("PRAGMA foreign_keys=ON")
                db.execute("PRAGMA busy_timeout=20000")

    def migrate(self):
        with self.engine.begin() as conn:
            conn.execute(text("CREATE TABLE IF NOT EXISTS album_schema (version VARCHAR(64) PRIMARY KEY)"))
            for file in sorted(Path(__file__).with_name("migrations").glob("*.sql")):
                params = {"v": file.stem}
                if not conn.scalar(text("SELECT version FROM album_schema WHERE version=:v"), params):
                    for stmt in file.read_text(encoding="utf8").split(";"):
                        if stmt.strip():
                            conn.execute(text(stmt))
                    conn.execute(text("INSERT INTO album_schema VALUES (:v)"), params)

    def page(self, group, limit, cursor):
        where, params = ["hidden=0"], {"n": limit + 1}
        if group != "all":
            where.append("role=:role")
            params["role"] = group
        if cursor:
            parts = cursor.split("_")
            if (len(parts) != 3 or not re.fullmatch(ID, parts[2])
                    or not all(stamp and display_time(stamp) == stamp for stamp in parts[:2])):
                raise HTTPException(422, "分页游标无效。")
            where.append("(display_at, created_at, id) < (:display, :stamp, :id)")
            params.update(display=parts[0], stamp=parts[1], id=parts[2])
        with self.engine.connect() as conn:
            rows = conn.execute(text("SELECT * FROM posts WHERE " + " AND ".join(where) + WALL_ORDER + " LIMIT :n"), params).all()
            items = hydrate(conn, rows[:limit])
            more = None
            if len(rows) > limit:
                last = rows[limit - 1]
                more = f"{last.display_at}_{last.created_at}_{last.id}"
            return {"items": items, "nextCursor": more}

    def tree(self):
        with self.engine.connect() as conn:
            # Keep the newest note when it leads the feed, then photos, then older notes.
            recent = conn.execute(text("SELECT * FROM posts WHERE hidden=0" + ORDER + " LIMIT 6")).all()
            pins = recent[:1] if recent and recent[0].cover_index is None else []
            pins += conn.execute(text("SELECT * FROM posts WHERE hidden=0 AND cover_index IS NOT NULL" + ORDER + " LIMIT 6")).all()
            pins += [r for r in recent if r.cover_index is None and r not in pins]
            return {"items": hydrate(conn, pins[:6])}

    def random(self, exclude):
        with self.engine.connect() as conn:
            row = conn.execute(text("""SELECT * FROM posts WHERE hidden=0
                ORDER BY CASE WHEN id=:last THEN 1 ELSE 0 END, random() LIMIT 1"""),
                               {"last": exclude}).first()
            return hydrate(conn, [row], True)[0] if row else None

    def publish(self, fields, streams, key=None, *, owner=False):
        author, body, display, cover, day = validate(fields, len(streams))
        if key is not None and not re.fullmatch(r"[a-zA-Z0-9._:-]{1,128}", key):
            raise HTTPException(422, "请求编号无效。")
        fingerprint = images.fingerprint([author, body, day or display, cover, owner], streams)
        post_id = uuid4().hex
        target = self.media / post_id
        moved = False
        try:
            with self.engine.begin() as conn:
                lock(conn)
                if key:
                    prior = conn.execute(text("SELECT * FROM posts WHERE request_key=:k"), {"k": key}).first()
                    if prior:
                        if prior.fingerprint != fingerprint:
                            raise HTTPException(409, "请求编号已被使用，请重新提交。")
                        return detail(conn, prior.id)
                images.check_space(self.cfg)
                with TemporaryDirectory(dir=self.cfg.data, prefix="stage-") as tmp:
                    stage = Path(tmp)
                    photos = [images.process(stream, stage, self.cfg) for stream in streams]
                    used = conn.scalar(text("SELECT COALESCE(SUM(bytes),0) FROM photos"))
                    if used + sum(p["bytes"] for p in photos) > self.cfg.quota:
                        raise HTTPException(507, "相册已满，请联系站主。")
                    images.check_space(self.cfg)
                    now = utc(datetime.now(UTC))
                    conn.execute(text("""INSERT INTO posts
                        (id,author,body,role,created_at,display_at,display_day,cover_index,request_key,fingerprint)
                        VALUES (:id,:author,:body,:role,:now,:display,:day,:cover,:key,:fingerprint)"""),
                        dict(id=post_id, author=author, body=body, role="owner" if owner else "guest",
                             now=now, display=display or now, day=day, cover=cover, key=key, fingerprint=fingerprint))
                    for i, photo in enumerate(photos):
                        conn.execute(text("""INSERT INTO photos
                            (id,post_id,position,width,height,thumb_width,thumb_height,bytes)
                            VALUES (:id,:post,:i,:width,:height,:thumb_width,:thumb_height,:bytes)"""),
                            dict(photo, post=post_id, i=i))
                    if photos:
                        stage.rename(target)
                        moved = True
                    result = detail(conn, post_id)
            return result
        except BaseException:
            if moved:
                shutil.rmtree(target)
            raise

    def moderate(self, action, post_id):
        if not re.fullmatch(ID, post_id):
            raise ValueError("无效的帖子 ID")
        with self.engine.begin() as conn:
            lock(conn)
            if action == "delete":
                stmt = "DELETE FROM posts WHERE id=:id"
            elif action in ("hide", "restore"):
                stmt = "UPDATE posts SET hidden=:hidden WHERE id=:id"
            else:
                raise ValueError("未知操作")
            if not conn.execute(text(stmt), {"id": post_id, "hidden": int(action == "hide")}).rowcount:
                raise ValueError("找不到帖子")
        if action == "delete" and (self.media / post_id).exists():
            shutil.rmtree(self.media / post_id)
