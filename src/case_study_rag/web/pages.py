"""The two pages, chat and map, and the files they load."""

from pathlib import Path

from fastapi import FastAPI, Response
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from starlette.types import Scope

FILES = Path(__file__).with_name("static")

# The browser refuses anything a page tries to load from elsewhere.
POLICY = (
    "default-src 'self'; "
    "script-src 'self' https://unpkg.com/maplibre-gl@6.23.1/; "
    "style-src 'self' https://unpkg.com/maplibre-gl@6.23.1/; "
    "connect-src 'self' https://tiles.openfreemap.org https://photon.komoot.io; "
    "img-src 'self' data: blob: https://tiles.openfreemap.org; "
    "worker-src blob: https://unpkg.com/maplibre-gl@6.23.1/; "
    "base-uri 'none'; "
    "form-action 'self'; "
    "frame-ancestors 'none'"
)
# "no-cache" lets the browser keep a copy but ask first, so an update shows at once.
HEADERS = {"Cache-Control": "no-cache", "X-Content-Type-Options": "nosniff"}


class _Files(StaticFiles):
    async def get_response(self, path: str, scope: Scope) -> Response:
        response = await super().get_response(path, scope)
        response.headers.update(HEADERS)
        return response


def add_pages(app: FastAPI) -> None:
    headers = {**HEADERS, "Content-Security-Policy": POLICY, "Referrer-Policy": "same-origin"}

    @app.get("/", include_in_schema=False)
    def chat() -> FileResponse:
        return FileResponse(FILES / "chat.html", headers=headers)

    @app.get("/map", include_in_schema=False)
    def store_map() -> FileResponse:
        return FileResponse(FILES / "map.html", headers=headers)

    app.mount("/static", _Files(directory=FILES), name="static")
