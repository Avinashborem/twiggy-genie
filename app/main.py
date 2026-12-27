"""One web service: the web app at /, REST under /api and MCP at /mcp."""
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.responses import FileResponse, JSONResponse

from . import auth
from .api import router
from .db import session_scope
from .errors import AppError
from .mcp_server import mcp
from .seed import seed

mcp_app = mcp.streamable_http_app()  # also creates the session manager used below


@asynccontextmanager
async def lifespan(_: FastAPI):
    seed()
    async with mcp.session_manager.run():
        yield


app = FastAPI(title="Twiggy Genie", lifespan=lifespan)


@app.exception_handler(AppError)
def app_error(_: Request, exc: AppError):
    return JSONResponse({"error": exc.code, "message": exc.message}, status_code=exc.status)


@app.middleware("http")
async def require_token_for_mcp(request: Request, call_next):
    """Reject /mcp without a valid token, even for listing tools."""
    if request.url.path.startswith("/mcp"):
        try:
            with session_scope() as db:
                auth.user_for_header(db, request.headers.get("authorization"))
        except AppError as exc:
            return JSONResponse({"error": exc.code, "message": exc.message}, status_code=401,
                                headers={"WWW-Authenticate": "Bearer"})
    return await call_next(request)


@app.get("/health")
def health():
    return {"ok": True}


@app.get("/")
def web_app():
    return FileResponse(Path(__file__).parent / "static" / "index.html")


app.include_router(router)
app.mount("/", mcp_app)  # last, so it only receives /mcp
