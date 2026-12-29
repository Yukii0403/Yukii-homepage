"""Check an isolated, restored copy. Never use the live app's settings or migrate."""
import argparse
import json
import os
import re
import sqlite3
from pathlib import Path

from PIL import Image
from sqlalchemy import create_engine, text
from sqlalchemy.engine import make_url
from sqlalchemy.exc import SQLAlchemyError


def verify(data, postgres_url=None):
    data = Path(data).resolve(strict=True)
    media = data / "media"
    if not media.is_dir() or media.is_symlink():
        raise ValueError("missing media")
    if postgres_url:
        url = make_url(postgres_url)
        if url.get_backend_name() != "postgresql":
            raise ValueError("expected PostgreSQL")
        engine = create_engine(url.set(drivername="postgresql+psycopg"), hide_parameters=True)
    else:
        source = data / "album.sqlite3"
        if not source.is_file() or source.is_symlink():
            raise ValueError("missing SQLite file")
        engine = create_engine("sqlite://", creator=lambda: sqlite3.connect(source.as_uri() + "?mode=ro", uri=True))
    try:
        with engine.connect() as db:
            if postgres_url:
                db.exec_driver_sql("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ, READ ONLY")
            else:
                if db.exec_driver_sql("PRAGMA integrity_check").scalar() != "ok" or db.exec_driver_sql("PRAGMA foreign_key_check").first():
                    raise ValueError("invalid SQLite backup")
            posts = db.scalar(text("SELECT COUNT(*) FROM posts"))
            hidden = db.scalar(text("SELECT COUNT(*) FROM posts WHERE hidden=1"))
            rows = db.execute(text("""SELECT p.id, p.post_id, p.width, p.height,
                p.thumb_width, p.thumb_height, p.bytes, posts.id AS parent
                FROM photos p LEFT JOIN posts ON posts.id=p.post_id"""))
            photos = failed = 0
            for r in rows:
                photos += 1
                if not r.parent or not all(re.fullmatch("[a-f0-9]{32}", s) for s in (r.id, r.post_id)):
                    failed += 1
                    continue
                folder = media / r.post_id
                try:
                    size = 0
                    for kind, dims in (("display", (r.width, r.height)), ("preview", (r.thumb_width, r.thumb_height))):
                        file = folder / f"{r.id}-{kind}.webp"
                        if folder.is_symlink() or file.is_symlink() or not file.is_file():
                            raise ValueError("missing image")
                        size += file.stat().st_size
                        with Image.open(file, formats=("WEBP",)) as im:
                            if im.size != dims:
                                raise ValueError("invalid dimensions")
                            im.load()
                    if size != r.bytes:
                        failed += 1
                except (OSError, ValueError, Image.DecompressionBombError):
                    failed += 1
            return dict(posts=posts, hidden=hidden, photos=photos, failed_photos=failed)
    finally:
        engine.dispose()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="只读核对隔离恢复的相册，请勿指向生产目录")
    parser.add_argument("data", type=Path, help="包含 media 的恢复目录")
    parser.add_argument("--postgres", action="store_true", help="使用 ALBUM_RESTORED_DATABASE_URL 指定的独立恢复库")
    args = parser.parse_args()
    url = os.getenv("ALBUM_RESTORED_DATABASE_URL") if args.postgres else None
    if args.postgres and not url:
        parser.error("缺少 ALBUM_RESTORED_DATABASE_URL")
    try:
        result = verify(args.data, url)
    except (OSError, ValueError, SQLAlchemyError):
        parser.exit(2, "核对失败，请检查恢复目录、数据库连接和数据完整性。\n")
    print(json.dumps(result))
    raise SystemExit(1 if result["failed_photos"] else 0)
