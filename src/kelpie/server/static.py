# SPDX-License-Identifier: AGPL-3.0-or-later
from starlette.exceptions import HTTPException
from starlette.responses import Response
from starlette.staticfiles import StaticFiles
from starlette.types import Scope

# Build output with a content hash in every file name.
IMMUTABLE = "_app/immutable/"


class SPAStaticFiles(StaticFiles):
    """Serves the built frontend, falling back to index.html for client-side routes."""

    async def get_response(self, path: str, scope: Scope) -> Response:
        try:
            response = await super().get_response(path, scope)
        except HTTPException as exc:
            # A missing build file stays a 404: answering with index.html would let a proxy
            # cache the page under the file's name, which happens when a browser asks an old
            # server for a new file during an upgrade.
            if exc.status_code != 404 or path == "api" or path.startswith(("api/", "_app/")):
                raise HTTPException(
                    exc.status_code, exc.detail, headers={"Cache-Control": "no-store"}
                ) from exc
            response = await super().get_response("index.html", scope)
        if path.startswith(IMMUTABLE) and response.status_code == 200:
            response.headers["Cache-Control"] = "public, max-age=31536000, immutable"
        else:
            response.headers["Cache-Control"] = "no-cache"
        return response
