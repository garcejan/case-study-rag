# O2 store assistant

Ask about O2 stores in Czech or English, or find them on a map. Answers come from O2's public store export: addresses, phone numbers, e-mails and opening hours. This is a sample project, not an official O2 service.

It is a case study in two parts. Where to look first:

| Part | See |
|---|---|
| Question answering over store data (RAG) | [Walkthrough notebook](notebooks/02_walkthrough.ipynb): one question, stage by stage |
| Exploring the data | [EDA notebook](notebooks/01_eda.ipynb) |
| Kubernetes: cluster, app and the four questions | [deploy/README.md](deploy/README.md) |

## Why it works this way

- **The export is small:** 139 stores. Each store is one text record, and a text search in code finds the right ones. No embeddings or vector database are needed.
- **One model call per question.** The model writes the sentence. Facts on the store card come straight from O2's record.
- **Answers are checked.** A phone number, e-mail or time that is not in the record never reaches the user.

# Architecture

One image runs as two services, `web` and `stores`. Click the diagram to enlarge it.

[![Architecture: the browser calls web, web asks stores for records and calls the model once, stores downloads the O2 export](assets/architecture.svg)](assets/architecture.svg)

# Where things are

```
src/case_study_rag/
  web/        the web service: chat page, map, /ask
  answering/  scope check, prompt, model, answer check, limits
  stores/     the stores service: O2 export, daily refresh, store lookup, store cards
  shared/     messages between the two services, logs, text helpers
tests/        tests and the question set
deploy/       Kubernetes files, scripts, answers to the Kubernetes questions
notebooks/    data exploration, and the walkthrough of one question
store-finder/ the first version of the map, now replaced by /map
assets/       the architecture diagram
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

# Try it on your computer

The app has two pages: a chat at `/` and a map at `/map`. Each answer links to its store on the map.

Every question takes the same way, with at most one model call:

1. **Scope check.** A question that is not about O2 stores gets a fixed reply.
2. **Store lookup.** Code finds the stores by town, name and the previous answer.
3. **Model.** It gets only those records and writes a short answer.
4. **Answer check.** Code compares phones, e-mails and times with the records. If one is wrong, the user sees only the store cards. If the model fails, the same.

Copy `.env.example` to `.env`. It is set up for Gemini: add your key from [Google AI Studio](https://aistudio.google.com/apikey) as `GOOGLE_API_KEY`, without quotes. On the free tier, Google may use the questions to improve its products. Claude and [Ollama](https://ollama.com/), which runs on your computer without a key, are in there too.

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

Then open http://localhost:8002. Follow-ups such as "a v sobotu?" work too. The server forgets a conversation after 30 idle minutes or a restart.

The map needs an internet connection: its library comes from unpkg.com and the map itself from OpenFreeMap. Place names typed into its search go to the public Photon geocoder at photon.komoot.io.

Without the page, ask at `/ask`. To continue a conversation, send back the `conversation` value from the answer:

```bash
curl -s localhost:8002/ask -H 'Content-Type: application/json' -d '{"question": "Jaké je telefonní číslo pro čestlickou pobočku O2?"}'
```

## Follow one question in the notebook

Type a question and see each stage: the records found, the prompt, the model's raw answer, the check and the final reply. It uses the model in `.env`, or a fake one without a key.

```bash
JUPYTER_PREFER_ENV_PATH=1 uv run --group eda jupyter lab notebooks/02_walkthrough.ipynb
```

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

Open http://localhost:8080, or ask from the command line. The answer then also says which pod and node each part ran on:

```bash
curl -s localhost:8080/ask -H 'Content-Type: application/json' -d '{"question": "Kdy má otevřeno O2 v Klatovech ve středu?"}'
```

Without a model, the answer is only store cards. To add one, fill in `.env` as above and store it as a Kubernetes Secret. Ollama on your computer is not reachable from the cluster.

```bash
kubectl --context kind-o2-stores -n o2-assistant create secret generic model --from-env-file=.env
```

```bash
kubectl --context kind-o2-stores -n o2-assistant rollout restart deployment/web
```

To change the key or the model later, delete the old Secret first, then run both commands again:

```bash
kubectl --context kind-o2-stores -n o2-assistant delete secret model
```

## Update and roll back

An update starts a new copy, waits until it is ready, and only then stops an old one. To update, deploy a newer image. To roll back, deploy the previous one:

```bash
deploy/deploy.sh IMAGE
```

See both under steady traffic, together with a version that cannot start. This takes about a minute and a half, uses a fake model, and counts every failed request:

```bash
python3 deploy/rollout_demo.py
```

`stores` runs in two copies. `web` runs in one, because it keeps conversations in memory. After an update of `web`, questions still work, but a follow-up no longer knows what it follows.

## Check or remove

Check the whole deployment, or remove the cluster. The check asks more than 30 questions, which also count towards the limits of your model:

```bash
python3 deploy/smoke_test.py
```

```bash
kind delete cluster --name o2-stores
```

The Kubernetes files are in [deploy/base](deploy/base), described in [deploy/README.md](deploy/README.md). The pipeline uses the same files with a saved export, a fixed date and a fake model ([overlays/ci](deploy/overlays/ci/kustomization.yaml)), so its result does not depend on O2 or a model provider.
