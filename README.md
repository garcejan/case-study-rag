# Store finder

A map of O2 stores. Search for a store, or type any Czech town or village to list the stores by distance.

```bash
uv run store-finder/server.py
```

Then open http://localhost:8000. It needs an internet connection: stores come from the live O2 export, the map from OpenFreeMap, and place names from the public Photon geocoder (typed searches are sent to photon.komoot.io).
