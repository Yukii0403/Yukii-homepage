import argparse
import json
from contextlib import ExitStack

import uvicorn
from fastapi import HTTPException

from .config import Settings
from .store import Store


def main():
    parser = argparse.ArgumentParser(description="Yukii Album 本机管理工具")
    commands = parser.add_subparsers(dest="command", required=True)
    server = commands.add_parser("serve")
    server.add_argument("--port", type=int, default=8000)
    commands.add_parser("migrate")
    publish = commands.add_parser("publish")
    publish.add_argument("--by", default="Yukii")
    publish.add_argument("--text", default="")
    publish.add_argument("--display-at", dest="displayAt")
    publish.add_argument("--cover-index", dest="coverIndex", default="")
    publish.add_argument("--photo", action="append", default=[])
    for action in ("hide", "restore", "delete"):
        commands.add_parser(action).add_argument("id")
    args = parser.parse_args()
    if args.command == "serve":
        uvicorn.run("album_backend.api:create_app", factory=True, host="127.0.0.1",
                    port=args.port, proxy_headers=False, limit_concurrency=32,
                    # OAuth callback query strings include a one-time authorization code.
                    access_log=not bool(Settings.load().github_client_id))
        return
    store = Store(Settings.load())
    try:
        store.migrate()
        if args.command == "publish":
            with ExitStack() as files:
                streams = [files.enter_context(open(path, "rb")) for path in args.photo]
                print(json.dumps(store.publish(vars(args), streams, owner=True), ensure_ascii=False))
        elif args.command != "migrate":
            store.moderate(args.command, args.id)
            print(args.command, args.id)
    except (ValueError, OSError, HTTPException) as exc:
        parser.error(str(exc))
    finally:
        store.engine.dispose()


if __name__ == "__main__":
    main()
