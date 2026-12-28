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

On `master` the pipeline also publishes the image to GitHub's container registry, tagged with the commit.

# Run it on Kubernetes

One image runs as two services:

- `web` (1 copy) takes a question at `/ask` and returns store cards. There is no language model yet.
- `stores` (2 copies, on different nodes) keeps the O2 data fresh and finds the stores.

You need Docker with 4 GB of memory, [kind](https://kind.sigs.k8s.io/) and `kubectl`. Create a cluster with one control-plane and two worker nodes, then build the image and deploy it:

```bash
kind create cluster --config deploy/kind/cluster.yaml
```

```bash
docker build -t o2-store-assistant:dev .
```

```bash
deploy/deploy.sh o2-store-assistant:dev
```

Ask a question. The answer also says which pod and node each part ran on:

```bash
curl -s localhost:8080/ask -H 'Content-Type: application/json' -d '{"question": "Kdy má otevřeno O2 v Klatovech ve středu?"}'
```

Check the whole deployment, or remove the cluster:

```bash
python3 deploy/smoke_test.py
```

```bash
kind delete cluster --name o2-stores
```

The Kubernetes files are in [deploy/base](deploy/base). The pipeline uses the same files with a saved export and a fixed date ([overlays/ci](deploy/overlays/ci/kustomization.yaml)), so its result does not depend on O2 being online.
