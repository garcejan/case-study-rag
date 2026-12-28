# Store finder

A map of O2 stores. Search for a store, or type any Czech town or village to list the stores by distance.

```bash
uv run store-finder/server.py
```

Then open http://localhost:8000. It needs an internet connection: stores come from the live O2 export, the map from OpenFreeMap, and place names from the public Photon geocoder (typed searches are sent to photon.komoot.io).

# Where things are

```
src/case_study_rag/
  web/        the web service: takes questions at /ask
  answering/  scope check, prompt, model, answer check, limits
  stores/     the stores service: O2 export, daily refresh, store lookup, store cards
  shared/     messages between the two services, logs, text helpers
tests/        tests and the question set
deploy/       Kubernetes files, deploy script, smoke test
store-finder/ the map
```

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

# Ask questions on your computer

Every question takes the same way, with at most one model call:

1. **Scope check.** A question that is not about O2 stores gets a fixed reply.
2. **Store lookup.** Code finds the stores by town, name and the previous answer.
3. **Model.** It gets only those records and writes a short answer.
4. **Answer check.** Code compares phones, e-mails and times with the records. If one is wrong, the user sees only the store cards. If the model fails, the same.

Copy `.env.example` to `.env`. It is set up for [Ollama](https://ollama.com/) with the small model `gemma3:4b`, which needs no key. Claude and Gemini are in there too.

```bash
cp .env.example .env
```

Start the two services, each in its own terminal:

```bash
SNAPSHOT=data/raw/export_2026-12-28.json PORT=8001 uv run o2-stores
```

```bash
STORES_URL=http://localhost:8001 PORT=8002 uv run --env-file .env o2-web
```

```bash
curl -s localhost:8002/ask -H 'Content-Type: application/json' -d '{"question": "Jaké je telefonní číslo pro čestlickou pobočku O2?"}'
```

To ask a follow-up such as "a v sobotu?", send the `conversation` value from the answer along with the next question. Conversations are forgotten after 30 idle minutes or a restart.

# Run it on Kubernetes

One image runs as two services:

- `web` (1 copy) takes a question at `/ask`, calls the model at most once, checks the answer and returns it with store cards. It keeps the conversations in memory.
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

Without a model, the answer is only store cards. To add one, put a hosted model and its key in `.env` and store them as a Kubernetes Secret. Ollama on your computer is not reachable from the cluster.

```bash
kubectl --context kind-o2-stores -n o2-assistant create secret generic model --from-env-file=.env
```

```bash
kubectl --context kind-o2-stores -n o2-assistant rollout restart deployment/web
```

Check the whole deployment, or remove the cluster:

```bash
python3 deploy/smoke_test.py
```

```bash
kind delete cluster --name o2-stores
```

The Kubernetes files are in [deploy/base](deploy/base). The pipeline uses the same files with a saved export, a fixed date and a fake model ([overlays/ci](deploy/overlays/ci/kustomization.yaml)), so its result does not depend on O2 or a model provider.
