from io import BytesIO

import pytest
from PIL import Image

from album_backend.store import Store
from album_backend.verify_backup import verify


def test_verify_media(settings):
    store = Store(settings)
    store.migrate()
    stream = BytesIO()
    Image.new("RGB", (240, 80)).save(stream, "PNG")
    post = store.publish({"text": "restore"}, [stream])
    store.moderate("hide", post["id"])
    store.engine.dispose()
    result = verify(settings.data, settings.database)
    assert result == {"posts": 1, "hidden": 1, "photos": 1, "failed_photos": 0}
    image = next((store.media / post["id"]).glob("*-preview.webp"))
    image.unlink()
    assert verify(settings.data, settings.database)["failed_photos"] == 1
    assert not image.exists()


def test_no_accidental_database(tmp_path):
    (tmp_path / "media").mkdir()
    with pytest.raises(ValueError):
        verify(tmp_path)
    assert not (tmp_path / "album.sqlite3").exists()
