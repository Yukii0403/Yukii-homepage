import os
import socket
import threading
import time
from dataclasses import replace
from uuid import uuid4

import httpx
import psycopg
import pytest
import uvicorn
from psycopg import sql
from sqlalchemy.engine import make_url

from album_backend.api import create_app
from album_backend.config import Settings


@pytest.fixture
def database():
    admin = os.getenv("ALBUM_TEST_PG_ADMIN")
    if not admin:
        yield ""
        return
    url = make_url(admin)
    assert url.host in ("localhost", "127.0.0.1") and url.database == "postgres"
    name = "album_test_" + uuid4().hex
    with psycopg.connect(admin, autocommit=True) as conn:
        conn.execute(sql.SQL("CREATE DATABASE {}").format(sql.Identifier(name)))
        try:
            yield url.set(database=name).render_as_string(hide_password=False)
        finally:
            conn.execute(sql.SQL("DROP DATABASE {} WITH (FORCE)").format(sql.Identifier(name)))


@pytest.fixture
def settings(tmp_path, database):
    return Settings(tmp_path / "private", database, rate=200)


@pytest.fixture
def live(settings):
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        origin = f"http://127.0.0.1:{sock.getsockname()[1]}"
        app = create_app(replace(settings, origins=(origin,)))
        server = uvicorn.Server(uvicorn.Config(app, log_level="error", proxy_headers=False))
        thread = threading.Thread(target=server.run, kwargs={"sockets": [sock]}, daemon=True)
        thread.start()
        try:
            for _ in range(300):
                if server.started or not thread.is_alive():
                    break
                time.sleep(0.025)
            assert server.started
            with httpx.Client(base_url=origin, headers={"Origin": origin}, timeout=45, trust_env=False) as client:
                yield client, app.state.store
        finally:
            server.should_exit = True
            thread.join(10)
            assert not thread.is_alive()
