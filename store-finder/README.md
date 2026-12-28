# Store finder

A map of O2 stores in Czechia. Search for a store, or type any town or village to list all stores by straight-line distance from it.

## Run

From the repository root:

```bash
uv run store-finder/server.py
```

Then open http://localhost:8000. Stop it with Ctrl+C. There is nothing to install or build, but it needs an internet connection.

## Files

- `index.html`: the whole app (map, search, store list).
- `server.py`: serves the page and passes the O2 export through at `/stores.json`. O2 sends no CORS header, so the browser cannot load the export directly.

## External services

| Service | Used for |
|---|---|
| [O2 export](https://www.o2.cz/servis/prodejny-export/export.json) | Stores, contacts and opening hours, downloaded on each page load |
| [OpenFreeMap](https://openfreemap.org) | Map tiles and style |
| [MapLibre GL JS](https://maplibre.org) | Map display, loaded from unpkg.com |
| [Photon](https://photon.komoot.io) | Finding towns and villages; receives the text typed in the search box |

If Photon is unavailable, store search still works.
