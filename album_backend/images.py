import hashlib
import json
import shutil
from pathlib import Path
from uuid import uuid4

from fastapi import HTTPException
from PIL import Image, ImageOps

from .config import FILE_LIMIT


def check_space(cfg, extra=0):
    if shutil.disk_usage(cfg.data).free < cfg.reserve + extra:
        raise HTTPException(507, "相册空间不足，请稍后再试。")


def fingerprint(fields, streams):
    digest = hashlib.sha256(json.dumps(fields, ensure_ascii=False).encode())
    for stream in streams:
        stream.seek(0, 2)
        if not 0 < stream.tell() <= FILE_LIMIT:
            raise HTTPException(413, "每张照片需非空且不超过 10 MiB。")
        stream.seek(0)
        digest.update(hashlib.file_digest(stream, "sha256").digest())
        stream.seek(0)
    return digest.hexdigest()


def process(stream, stage: Path, cfg):
    photo_id = uuid4().hex
    try:
        with Image.open(stream, formats=("JPEG", "PNG", "WEBP")) as source:
            if source.width * source.height > cfg.pixels:
                raise HTTPException(422, f"单张照片不能超过 {cfg.pixels} 像素。")
            if getattr(source, "is_animated", False):
                raise HTTPException(422, "请上传静态照片。")
            source.load()
            ImageOps.exif_transpose(source, in_place=True)
            source.thumbnail((1920, 1920), Image.Resampling.LANCZOS)
            image = source.convert("RGBA" if source.has_transparency_data else "RGB")
    except HTTPException:
        raise
    except Exception as exc:
        raise HTTPException(422, "照片无法解码，请使用完整的 JPEG、PNG 或 WebP。") from exc

    image.info.clear()
    result = {"id": photo_id, "width": image.width, "height": image.height, "bytes": 0}
    with image:
        for kind, quality in (("display", 88), ("preview", 84)):
            if kind == "preview":
                image.thumbnail((640, 640), Image.Resampling.LANCZOS)
                result.update(thumb_width=image.width, thumb_height=image.height)
            path = stage / f"{photo_id}-{kind}.webp"
            image.save(path, "WEBP", quality=quality, method=4)
            result["bytes"] += path.stat().st_size
    return result
