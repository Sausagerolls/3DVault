import asyncio
import logging
import re
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse
from fastapi.staticfiles import StaticFiles

from . import api_auth, api_cameras, api_home, api_misc, api_models, api_print, api_orca, api_printhost, api_slicersync, api_spools, api_storage, spoolpresets, storage, updates
from .announce import announcer
from .config import settings
from .db import create_schema, init_engine, session_scope
from .printing import manager
from .seed import seed_defaults

logging.basicConfig(level=logging.INFO, format="%(asctime)s api %(levelname)s %(message)s")

init_engine()
create_schema()
seed_defaults()
# A move cut short when the add-on stopped mustn't hold back writes; it starts over when asked.
storage.clear_stale_moving()



@asynccontextmanager
async def lifespan(_: FastAPI):
    api_slicersync.write_all()
    with session_scope() as db:
        spoolpresets.sync_quietly(db)
    manager.start()
    await announcer.start(settings.port, app.version)
    update_check = asyncio.create_task(updates.run_daily())
    yield
    update_check.cancel()
    await announcer.stop()


app = FastAPI(title="3DVault", version=updates.current_version(), docs_url="/api/docs", openapi_url="/api/openapi.json", lifespan=lifespan)
app.include_router(api_auth.router)
app.include_router(api_models.router)
app.include_router(api_misc.router)
app.include_router(api_print.router)
app.include_router(api_cameras.router)
app.include_router(api_spools.router)
app.include_router(api_home.router)
app.include_router(api_printhost.router)
app.include_router(api_printhost.queue_router)
app.include_router(api_storage.router)
app.include_router(api_slicersync.router)
app.include_router(api_orca.router)
app.include_router(updates.router)


@app.get("/api/health")
def health():
    return {"ok": True}


@app.exception_handler(storage.LibraryOffline)
async def library_offline(_: Request, exc: storage.LibraryOffline):
    return JSONResponse({"detail": str(exc)}, status_code=503)


@app.exception_handler(ValueError)
async def value_error(_: Request, exc: ValueError):
    return JSONResponse({"detail": str(exc)}, status_code=400)


# Serve the built React app; unknown non-API paths fall back to index.html for client routing.
if (settings.web_dir / "index.html").exists():
    app.mount("/assets", StaticFiles(directory=settings.web_dir / "assets"), name="assets")

    @app.get("/{path:path}", include_in_schema=False)
    def spa(path: str, request: Request):
        if path.startswith("api/"):
            return JSONResponse({"detail": "Not found"}, status_code=404)
        candidate = (settings.web_dir / path).resolve()
        if path and path != "index.html" and candidate.is_file() and settings.web_dir.resolve() in candidate.parents:
            return FileResponse(candidate)
        return HTMLResponse(_index_html(request), headers={"Cache-Control": "no-cache"})


_INGRESS_PATH = re.compile(r"/api/hassio_ingress/[A-Za-z0-9_-]+")


def _index_html(request: Request) -> str:
    """index.html with a <base> tag, so its relative asset paths work from any page.

    Under Home Assistant ingress the app is served below a path prefix, which the Supervisor
    sends in X-Ingress-Path. Only a well-formed ingress path is used, since anyone who can
    reach the port can send the header.
    """
    root = request.headers.get("x-ingress-path", "")
    if not _INGRESS_PATH.fullmatch(root):
        root = ""
    html = (settings.web_dir / "index.html").read_text()
    head = f'<base href="{root}/" /><script>window.__VAULT_ROOT__ = "{root}"; window.__VAULT_PORT__ = "{settings.port}";</script>'
    return html.replace("<head>", "<head>" + head, 1)
