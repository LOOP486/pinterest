from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.responses import HTMLResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from starlette.middleware.trustedhost import TrustedHostMiddleware

from . import config

from .api.routes import router
from .config import BASE_DIR, IMAGE_DIR
from .db import init_db
from .services import run_pinterest_test


@asynccontextmanager
async def lifespan(app: FastAPI):
    config.prepare_data()
    config.reload_runtime_config_from_env()
    init_db()
    await run_pinterest_test(force=False)
    yield


app = FastAPI(
    title="Reference Board Finder",
    version=(BASE_DIR / "VERSION").read_text().strip(),
    lifespan=lifespan,
)
app.add_middleware(
    TrustedHostMiddleware, allowed_hosts=["localhost", "127.0.0.1", "testserver"]
)


@app.middleware("http")
async def same_origin(request: Request, call_next):
    origin = request.headers.get("origin")
    if origin and origin != str(request.base_url).rstrip("/"):
        return JSONResponse({"detail": "只接受本地工作台请求"}, status_code=403)
    return await call_next(request)


app.include_router(router, prefix="/api")
app.mount("/images", StaticFiles(directory=IMAGE_DIR, check_dir=False), name="images")

STATIC_DIR = BASE_DIR / "app" / "static"
if STATIC_DIR.exists():
    app.mount("/ui", StaticFiles(directory=STATIC_DIR, html=True), name="ui")


@app.get("/", response_class=HTMLResponse)
def root():
    index = STATIC_DIR / "index.html"
    if index.exists():
        return HTMLResponse(index.read_text(encoding="utf-8"))
    return HTMLResponse("<h1>Reference Board Finder</h1><p>UI not found.</p>")
