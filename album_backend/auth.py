"""One GitHub owner, no visitor accounts. One application worker, as for the upload gate."""
import base64
import hashlib
import secrets
import time
from urllib.parse import urlencode, urlsplit

import httpx
from fastapi import HTTPException, Request
from fastapi.responses import HTMLResponse, RedirectResponse
from sqlalchemy.exc import SQLAlchemyError
from starlette.concurrency import run_in_threadpool

from .views import report

CALLBACK = "/api/album/auth/callback"
SESSION_TTL = 30 * 86400
FLOW_TTL = 600


def same_origin(request, cfg):
    origin = request.headers.get("origin")
    if origin not in cfg.origins or origin != str(request.base_url).rstrip("/"):
        raise HTTPException(403, "请从本站操作。")
    return origin


async def github_id(cfg, code, verifier, redirect):
    # Only public profile data. Discard the GitHub token after reading the numeric ID.
    async with httpx.AsyncClient(timeout=10, headers={"Accept": "application/json"}) as client:
        response = await client.post("https://github.com/login/oauth/access_token", data={
            "client_id": cfg.github_client_id, "client_secret": cfg.github_secret,
            "code": code, "code_verifier": verifier, "redirect_uri": redirect,
        })
        response.raise_for_status()
        token = response.json().get("access_token")
        if not token:
            raise HTTPException(403, "授权无效，请回到 /admin 重新登录。")
        user = await client.get("https://api.github.com/user", headers={"Authorization": f"Bearer {token}"})
        user.raise_for_status()
        return user.json()["id"]


class OwnerAuth:
    def __init__(self, cfg):
        self.cfg = cfg
        self.flows = {}
        self.sessions = {}

    def enabled(self, request):
        origin = str(request.base_url).rstrip("/")
        return bool(self.cfg.github_owner_id > 0 and self.cfg.github_client_id and self.cfg.github_secret
                    and origin in self.cfg.origins and (origin.startswith("https://")
                    or urlsplit(origin).hostname in ("127.0.0.1", "localhost", "::1")))

    @staticmethod
    def cookie(request, name):
        return ("__Host-" if request.url.scheme == "https" else "") + "album_" + name

    def is_owner(self, request):
        token = request.cookies.get(self.cookie(request, "session"))
        return self.enabled(request) and self.sessions.get(token, 0) > time.monotonic()

    def install(self, app, limiter):
        cfg = self.cfg

        @app.get("/api/album/session")
        async def session(request: Request):
            return {"owner": self.is_owner(request)}

        @app.get("/admin", response_class=HTMLResponse)
        async def admin(request: Request):
            if not self.enabled(request):
                raise HTTPException(503, "此站点尚未配置 GitHub 登录。")
            stats = ""
            if self.is_owner(request):
                action, label = "logout", "退出登录"
                try:
                    stats = await run_in_threadpool(report, request.app.state.store.engine)
                except SQLAlchemyError:
                    stats = "<p>访问统计暂时不可用。</p>"
            else:
                action, label = "github", "通过 GitHub 登录"
            return f"""<!doctype html><html lang="zh-CN"><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>Yukii · Album</title>
<link rel="icon" href="/assets/favicon.svg" type="image/svg+xml">
<style>body{{background:#f5f9ff;color:#285b91;text-align:center;margin:clamp(24px,9vh,100px) auto 32px}}
h1{{font:italic 42px Georgia}}button,a{{font:16px/3 system-ui;color:inherit}}
button{{cursor:pointer;background:white;border:1px solid #a6c8e7;border-radius:8px;padding:0 24px}}
section{{margin:24px auto;max-width:32rem;background:white;border:1px solid #dae8f5;
border-radius:16px;padding:16px clamp(10px,3vw,24px);font:15px/1.6 system-ui,sans-serif}}
table{{border-collapse:collapse;width:100%;font-variant-numeric:tabular-nums;text-align:right}}
caption{{text-align:left;font-weight:600;font-size:17px;padding-bottom:10px}}
th,td{{padding:9px 2px;border-bottom:1px solid #e5eff8}}th:first-child{{text-align:left}}
thead,small{{color:#526c87;font-size:13px}}tfoot{{font-weight:600}}
small{{display:block;text-align:left;margin-top:14px}}
</style>
<h1>Album ❄︎</h1><form method="post" action="/api/album/auth/{action}">
<button>{label}</button></form><a href="/album.html#decorate">Decorate</a>{stats}</html>"""

        @app.post("/api/album/auth/github")
        async def start(request: Request):
            origin = same_origin(request, cfg)
            if not self.enabled(request):
                raise HTTPException(503, "尚未配置登录。")
            limiter.check(request.client.host if request.client else "local")
            now = time.monotonic()
            self.flows = {k: v for k, v in self.flows.items() if v[0] > now}
            self.sessions = {k: v for k, v in self.sessions.items() if v > now}
            if len(self.flows) >= 1024:
                raise HTTPException(429, "请稍后再试。")
            state, verifier, nonce = (secrets.token_urlsafe(32) for _ in range(3))
            self.flows[nonce] = (now + FLOW_TTL, state, verifier, origin)
            challenge = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).decode().rstrip("=")
            response = RedirectResponse("https://github.com/login/oauth/authorize?" + urlencode({
                "client_id": cfg.github_client_id, "redirect_uri": origin + CALLBACK, "scope": "",
                "state": state, "code_challenge": challenge, "code_challenge_method": "S256",
            }), 303)
            response.set_cookie(self.cookie(request, "login"), nonce, max_age=FLOW_TTL,
                                httponly=True, secure=request.url.scheme == "https", samesite="lax")
            return response

        @app.get(CALLBACK)
        async def callback(request: Request, state: str = "", code: str = ""):
            flow = self.flows.pop(request.cookies.get(self.cookie(request, "login")), None)
            if (not self.enabled(request) or not flow or flow[0] <= time.monotonic()
                    or not secrets.compare_digest(flow[1].encode(), state.encode())
                    or flow[3] != str(request.base_url).rstrip("/") or not code):
                raise HTTPException(403, "授权已取消或过期，请回到 /admin 重新登录。")
            try:
                user = await github_id(cfg, code, flow[2], flow[3] + CALLBACK)
            except (httpx.HTTPError, ValueError, KeyError, AttributeError, TypeError):
                raise HTTPException(502, "无法验证 GitHub 身份，请稍后再试。") from None
            if user != cfg.github_owner_id:
                raise HTTPException(403, "这个 GitHub 账号不是站主。")
            secure = request.url.scheme == "https"
            response = RedirectResponse("/album.html#decorate", 303)
            response.delete_cookie(self.cookie(request, "login"), secure=secure)
            name = self.cookie(request, "session")
            self.sessions.pop(request.cookies.get(name), None)
            token = secrets.token_urlsafe(32)
            self.sessions[token] = time.monotonic() + SESSION_TTL
            response.set_cookie(name, token, max_age=SESSION_TTL, httponly=True, secure=secure, samesite="lax")
            return response

        @app.post("/api/album/auth/logout")
        async def logout(request: Request):
            same_origin(request, cfg)
            name = self.cookie(request, "session")
            self.sessions.pop(request.cookies.get(name), None)
            response = RedirectResponse("/album.html", 303)
            response.delete_cookie(name, secure=request.url.scheme == "https")
            return response
