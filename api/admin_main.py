"""The management service exposes no player, registration or public game routes."""
from pathlib import Path
from urllib.parse import urlsplit

from fastapi import Depends, FastAPI, HTTPException, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import FileResponse, JSONResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles

import auth
import engagement
import maintenance
import quota
import reviews
import workspace
import support
from services import ADMIN_ORIGIN, CONTENT_ORIGIN, connect

if not ADMIN_ORIGIN:
    raise RuntimeError("The management service requires its own origin")

HOST = urlsplit(ADMIN_ORIGIN).netloc
ASSETS = Path(__file__).resolve().parent / "console"
PAGES = ("overview","jobs","games","reports","logs","reviews","accounts","budget","changes","support")
app = FastAPI(title="Playground Admin", openapi_url=None, docs_url=None, redoc_url=None)
app.include_router(auth.admin_router)
for module in (workspace, maintenance, reviews, quota, engagement, support):
    app.include_router(module.admin_router, dependencies=[Depends(auth.require_maintainer)])


@app.middleware("http")
async def guard(request: Request, call_next):
    if request.url.path != "/health" and request.headers.get("host","").lower() != HOST:
        return JSONResponse({"detail":"地址无效。"},status_code=400)
    if request.method not in ("GET","HEAD"):
        size = request.headers.get("content-length","")
        if not size.isascii() or not size.isdigit() or len(size)>5 or int(size)>8192:
            return JSONResponse({"detail":"提交内容过大。"},status_code=413)
    response = await call_next(request)
    response.headers.update({
        "Cache-Control":"private, no-store",
        "X-Content-Type-Options":"nosniff",
        "X-Frame-Options":"DENY",
        "X-Robots-Tag":"noindex, nofollow",
        "Referrer-Policy":"no-referrer",
        "Cross-Origin-Opener-Policy":"same-origin",
        "Cross-Origin-Resource-Policy":"same-origin",
        "Permissions-Policy":"camera=(), microphone=(), geolocation=()",
        "Content-Security-Policy":(
            "default-src 'none'; base-uri 'none'; frame-ancestors 'none'; form-action 'self'; "
            f"script-src 'self'; style-src 'self'; img-src 'self' data: {CONTENT_ORIGIN}; "
            f"frame-src {CONTENT_ORIGIN}; connect-src 'self' {CONTENT_ORIGIN}"
        ),
    })
    return response


@app.exception_handler(RequestValidationError)
async def invalid(request: Request, exc: RequestValidationError):
    return JSONResponse({"detail":"提交内容有误，请检查后重试。"}, status_code=422)


@app.get("/health")
def health():
    with connect() as db:
        db.execute("SELECT scope FROM sessions LIMIT 1")
    if not all((ASSETS/file).is_file() for file in ("index.html","assets/console.js","assets/console.css")):
        raise HTTPException(503,"管理页面未就绪。")
    return {"ok":True}


@app.get("/")
def root(user=Depends(auth.current_admin)):
    return RedirectResponse("/overview" if user else "/login",status_code=303)


@app.get("/login")
def login(user=Depends(auth.current_admin)):
    if user:
        return RedirectResponse("/overview",status_code=303)
    return FileResponse(ASSETS/"index.html")


def console(request:Request,user=Depends(auth.current_admin)):
    if not user:
        return RedirectResponse("/login?next="+request.url.path[1:],status_code=303)
    return FileResponse(ASSETS/"index.html")


for page in PAGES:
    app.add_api_route("/"+page, console, methods=["GET"])
app.mount("/assets", StaticFiles(directory=ASSETS/"assets"), name="assets")
