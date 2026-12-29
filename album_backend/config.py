import os
from dataclasses import dataclass, field
from pathlib import Path

from dotenv import dotenv_values

ROOT = Path(__file__).resolve().parent.parent
MIB = 1024 * 1024
FILE_LIMIT = 10 * MIB
BODY_LIMIT = 6 * FILE_LIMIT + MIB


@dataclass(frozen=True)
class Settings:
    data: Path
    database: str = ""
    origins: tuple[str, ...] = ("http://127.0.0.1:8000", "http://localhost:8000")
    rate: int = 10
    quota: int = 4096 * MIB
    reserve: int = 256 * MIB
    pixels: int = 24_000_000

    github_client_id: str = ""
    github_secret: str = field(default="", repr=False)
    github_owner_id: int = 0  # Owner login is disabled until explicitly configured.

    @classmethod
    def load(cls):
        env = {**dotenv_values(ROOT / ".env"), **os.environ}
        origins = env.get("ALBUM_ORIGINS", ",".join(cls.origins))
        return cls(
            (ROOT / env.get("ALBUM_DATA", ".album-data")).resolve(),
            env.get("ALBUM_DATABASE_URL") or "",
            tuple(x.strip().rstrip("/") for x in origins.split(",") if x.strip()),
            int(env.get("ALBUM_WRITES_PER_MINUTE", 10)),
            int(env.get("ALBUM_QUOTA_MIB", 4096)) * MIB,
            int(env.get("ALBUM_RESERVE_MIB", 256)) * MIB,
            int(env.get("ALBUM_MAX_PIXELS", 24_000_000)),
            github_client_id=env.get("ALBUM_GITHUB_CLIENT_ID") or "",
            github_secret=env.get("ALBUM_GITHUB_CLIENT_SECRET") or "",
            github_owner_id=int(env.get("ALBUM_GITHUB_OWNER_ID") or cls.github_owner_id),
        )
