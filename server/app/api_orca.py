"""Opening library files in OrcaSlicer, and the OrcaSlicer plugin's view of the web app.

OrcaSlicer opens orcaslicer://open?file=<url> links by downloading the URL and loading the file
onto the plate. It can't sign in, so the web app first asks for a short-lived link to the file
here and hands that to OrcaSlicer.

The plugin's 3DVault tab shows the web app. It signs in with the API key it already has by
posting it to /api/v1/auth/key-session, which starts an ordinary web session.
"""

import re
import secrets
import time
from pathlib import Path
from urllib.parse import quote

from fastapi import APIRouter, Depends, Form, HTTPException
from fastapi.responses import FileResponse, RedirectResponse
from sqlalchemy.orm import Session

from . import api_auth
from .api_models import _file_or_404
from .auth import _digest, current_user, issue_token
from .db import get_db
from .library import file_path
from .models import File, Token, User, utcnow

router = APIRouter(prefix="/api/v1", tags=["orcaslicer"])

LINK_SECONDS = 600
# token -> (file id, expiry). Kept in memory: links only need to outlive one download.
_links: dict[str, tuple[int, float]] = {}


def _safe_name(name: str) -> str:
    stem = re.sub(r"[^\w .()+-]", "_", name).strip() or "model"
    return stem[:150]


@router.post("/files/{file_id}/open-link")
def open_link(file_id: int, db: Session = Depends(get_db), user: User = Depends(current_user)):
    f = _file_or_404(db, file_id)
    now = time.time()
    for k in [k for k, (_, exp) in _links.items() if exp < now]:
        _links.pop(k, None)
    token = secrets.token_urlsafe(24)
    _links[token] = (f.id, now + LINK_SECONDS)
    # OrcaSlicer names the download after the last part of the path, so end it with the file name.
    # OrcaSlicer decodes the whole link before fetching it, so keep the name free of spaces.
    # Plain ASCII only: anything percent-encoded would stay encoded in the downloaded file's name.
    url_name = re.sub(r"[^A-Za-z0-9._()-]", "_", Path(f.rel_path).name)[:150]
    return {"path": f"/api/v1/open-file/{token}/{quote(url_name)}"}


@router.get("/open-file/{token}/{name}")
def open_file(token: str, name: str, db: Session = Depends(get_db)):
    entry = _links.get(token)
    if entry is None or entry[1] < time.time():
        _links.pop(token, None)
        raise HTTPException(404, "This link has expired. Open the file from 3DVault again.")
    f = db.get(File, entry[0])
    if f is None:
        raise HTTPException(404)
    path = file_path(f)
    if not path.exists():
        raise HTTPException(404, "File missing on disk")
    return FileResponse(path, filename=_safe_name(Path(f.rel_path).name), media_type="application/octet-stream")


@router.post("/auth/key-session")
def key_session(key: str = Form(""), next: str = Form("/"), db: Session = Depends(get_db)):
    """Start a web session from an API key, for the OrcaSlicer plugin's tab."""
    target = next if next.startswith("/") and not next.startswith("//") else "/"
    token = db.query(Token).filter(Token.token_hash == _digest(key.strip())).first() if key.strip() else None
    if token is None or (token.expires_at and token.expires_at < utcnow()):
        # Fall through to the sign-in page rather than an error page.
        return RedirectResponse(target, status_code=303)
    response = RedirectResponse(target, status_code=303)
    api_auth._set_cookie(response, issue_token(db, token.user, "session", "OrcaSlicer"))
    return response


# The plugin ships in the image; in a checkout it's in the repository's slicer folder.
PLUGIN_PATHS = [Path("/app/plugins/3dvault.py"), Path(__file__).resolve().parents[2] / "slicer" / "orca" / "3dvault.py"]


@router.get("/orca-plugin")
def orca_plugin(user: User = Depends(current_user)):
    """The OrcaSlicer plugin that matches this server, for Settings > Get the apps."""
    for path in PLUGIN_PATHS:
        if path.is_file():
            return FileResponse(path, filename="3dvault.py", media_type="text/x-python")
    raise HTTPException(404, "The OrcaSlicer plugin isn't included with this server.")
