"""Serve the built web app, with rules that keep generated content harmless."""

from __future__ import annotations

from pathlib import Path

from starlette.responses import Response
from starlette.staticfiles import StaticFiles
from starlette.types import Scope

# Made by "npm run build" in web/. Without it, the server is only an API.
WEB_DIR = Path(__file__).parents[2] / "web" / "dist"

_HEADERS = {
    # The page shows documents that a model wrote: no foreign script or image.
    "Content-Security-Policy": (
        "default-src 'self'; style-src 'self' 'unsafe-inline'; "
        "img-src 'self' data:; font-src 'self' data:; "
        "object-src 'none'; base-uri 'none'; form-action 'self'; "
        "frame-ancestors 'none'"
    ),
    "X-Content-Type-Options": "nosniff",
    "Referrer-Policy": "no-referrer",
}


class _WebFiles(StaticFiles):
    async def get_response(self, path: str, scope: Scope) -> Response:
        """Return a file with the security and cache headers."""
        response = await super().get_response(path, scope)
        response.headers.update(_HEADERS)
        # Vite puts a hash in the names of assets, but index.html keeps its name.
        response.headers["Cache-Control"] = (
            "public, max-age=31536000, immutable"
            if path.startswith("assets")
            else "no-cache"
        )
        return response


def web_app(directory: Path) -> StaticFiles:
    """Return an application that serves the web app from this directory."""
    return _WebFiles(directory=directory, html=True)
