from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.responses import HTMLResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from starlette.middleware.trustedhost import TrustedHostMiddleware

from .api.routes import router
from .config import BASE_DIR, IMAGE_DIR
from .db import init_db
from .pinterest_browser import close as close_pinterest_browser
from .services import run_pinterest_test


@asynccontextmanager
async def lifespan(app: FastAPI):
    init_db()
    try:
        pin = await run_pinterest_test(force=False)
        status = pin.get("status") or "unknown"
        msg = pin.get("message") or ""
        print(f"[startup] Pinterest status={status} message={msg}")
    except Exception as exc:
        print(f"[startup] Pinterest status probe failed: {type(exc).__name__}: {exc}")
    try:
        yield
    finally:
        await close_pinterest_browser()


app = FastAPI(title="Reference Board Finder", version="0.5.9", lifespan=lifespan)
app.add_middleware(TrustedHostMiddleware, allowed_hosts=["127.0.0.1", "localhost"])


@app.middleware("http")
async def same_origin_writes(request: Request, call_next):
    if request.method not in {"GET", "HEAD", "OPTIONS"}:
        origin = request.headers.get("origin")
        site = request.headers.get("sec-fetch-site")
        if (origin and origin != str(request.base_url).rstrip("/")) or site == "cross-site":
            return JSONResponse({"detail": "请从本地工作台发起操作。"}, status_code=403)
    return await call_next(request)


app.include_router(router, prefix="/api")
app.mount("/images", StaticFiles(directory=IMAGE_DIR), name="images")

STATIC_DIR = BASE_DIR / "app" / "static"
if STATIC_DIR.exists():
    app.mount("/ui", StaticFiles(directory=STATIC_DIR, html=True), name="ui")


@app.get("/", response_class=HTMLResponse)
def root():
    index = STATIC_DIR / "index.html"
    if index.exists():
        return HTMLResponse(index.read_text(encoding="utf-8"))
    return HTMLResponse("<h1>Reference Board Finder</h1><p>UI not found.</p>")
