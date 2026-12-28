# Store finder

A map of O2 stores. Search for a store, or type any Czech town or village to list the stores by distance.

```bash
uv run store-finder/server.py
```

Then open http://localhost:8000. It needs an internet connection: stores come from the live O2 export, the map from OpenFreeMap, and place names from the public Photon geocoder (typed searches are sent to photon.komoot.io).

# Development

You need [uv](https://docs.astral.sh/uv/). Install the project and its tools:

```bash
uv sync
```

Before a push, run the same checks as the pipeline:

```bash
uv run pre-commit run --all-files
uv run pytest
```

The first command covers linting, formatting and types, and scans staged changes for secrets. To run it on every commit, use `uv run pre-commit install`. That does not work on a computer where `core.hooksPath` is set, for example by a company secret scanner. Leave that setting alone and run the command by hand.

The tests include a quality gate for the store lookup: it must find the right store for at least 95% of the questions in [questions.toml](tests/questions.toml).

Every push runs them on GitHub ([ci.yml](.github/workflows/ci.yml)). Work on a branch, open a pull request, and merge only when the checks are green.

For Kubernetes you also need Docker and [kind](https://kind.sigs.k8s.io/). This creates a cluster with one control-plane and two worker nodes:

```bash
kind create cluster --config deploy/kind/cluster.yaml
```
