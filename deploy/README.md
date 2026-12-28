# The app on Kubernetes

Part 2 of the case study: what runs in the cluster, and answers to the four questions. How to start it is in the [main README](../README.md#run-it-on-kubernetes).

## What is deployed

The cluster has three nodes: one control-plane and two workers. The app has two parts that talk to each other over the network.

```mermaid
flowchart LR
    user([Browser]) -->|localhost:8080| websvc
    subgraph cluster [Cluster o2-stores]
        websvc[Service web] --> web
        storessvc[Service stores]
        subgraph w1 [worker]
            web[Pod web]
            s1[Pod stores 1]
        end
        subgraph w2 [worker 2]
            s2[Pod stores 2]
        end
        web -->|POST /find| storessvc
        storessvc --> s1
        storessvc --> s2
    end
    s1 & s2 -->|daily at 3:00| o2[(O2 export)]
    web -->|one call per question| llm[(Gemini)]
```

| Part | Copies | Job |
|---|---|---|
| `web` | 1 | Chat page, map, model call, answer check, conversations in memory |
| `stores` | 2, on different workers | Downloads the O2 export and finds stores |

`web` may run on either worker. Each answer names the pods and nodes that produced it, so you can see the traffic between nodes.

| File | Defines |
|---|---|
| [kind/cluster.yaml](kind/cluster.yaml) | The cluster: three nodes and the open port |
| [base/web.yaml](base/web.yaml), [base/stores.yaml](base/stores.yaml) | A Deployment and a Service for each part |
| [overlays/local](overlays/local/kustomization.yaml), [overlays/ci](overlays/ci/kustomization.yaml) | What differs between the demo and the pipeline |
| [deploy.sh](deploy.sh) | Deploys an image and waits until it is ready |
| [smoke_test.py](smoke_test.py) | Asks the running app real questions |
| [rollout_demo.py](rollout_demo.py) | Updates and rolls back under steady traffic |

## 1. What are the basic parts of a Kubernetes cluster?

**The control plane** decides what should run and where:

- **API server:** the only entrance. `kubectl`, the pipeline and all other parts talk to it.
- **etcd:** the database with the desired and the current state of the cluster.
- **Scheduler:** picks a node for each new pod.
- **Controller manager:** keeps comparing the two states and fixes differences, for example by replacing a pod that died.

**Worker nodes** run the app:

- **kubelet:** starts the containers on its node and checks their health.
- **Container runtime:** runs the containers, here containerd.
- **kube-proxy:** sends traffic for a Service to one of its pods. Some network plugins do this job themselves.

**The objects used in this app:**

| Object | What it does here |
|---|---|
| Pod | One running copy of `web` or `stores` |
| Deployment | Keeps the right number of copies and runs updates |
| Service | A fixed address for pods that come and go. `web` calls `http://stores:8000` and does not know which pod answers |
| Secret | The model name and its API key |
| Namespace | Keeps the app separate and refuses pods that ask for extra rights |

## 2. How does Kubernetes differ from Red Hat OpenShift?

Kubernetes is the open-source engine. OpenShift is a commercial platform from Red Hat with Kubernetes inside, plus the parts you would otherwise choose, install and maintain yourself.

| | Kubernetes | OpenShift |
|---|---|---|
| What you get | The core. You add the rest | A complete platform with support from Red Hat |
| Price | Free, you pay for running it | Subscription |
| Container rights | You turn on the rules | Strict by default: no root, and each project gets its own range of user IDs |
| Access from outside | Ingress or Gateway API, with a controller you install | Routes, with a router included |
| Images and builds | Your own registry and pipeline | Registry included, builds and pipelines available |
| Monitoring, web console | You add them | Included |
| Tools | `kubectl` | `oc`, which also does what `kubectl` does |
| On Azure | AKS | Azure Red Hat OpenShift |

**What would change for this app:** very little, because OpenShift runs the same Deployments and Services.

- Remove `runAsUser: 10001`. By default OpenShift chooses the user ID itself and [refuses one outside the project's range](https://docs.redhat.com/en/documentation/openshift_container_platform/4.14/html/authentication_and_authorization/managing-pod-security-policies).
- Replace the open port with a Route.

**When to choose which:** OpenShift suits a company that wants one supported platform for many teams, often in its own data centre. For a team already on Azure, AKS is the simpler start.

## 3. How does the app get from the repository to the cluster?

Every push starts the [pipeline](../.github/workflows/ci.yml):

1. **Check:** lint, types and tests. The tests include a set of questions that must find the right store.
2. **Build:** one image for both parts, scanned for known vulnerabilities and secrets.
3. **Try:** the pipeline creates a temporary cluster with two workers, deploys the image and asks it real questions.
4. **Publish**, only after a merge to `master`: the image goes to the GitHub registry, named by its commit, so it is always clear which code is running.
5. **Deploy:** `deploy.sh` puts the image name into the Kubernetes files, applies them and waits until all copies are ready.

GitHub cannot reach a cluster on a laptop, so step 5 also uses a temporary cluster there. The demo cluster gets the same image with one command.

**In production on Azure**, the same steps would use Azure Container Registry, AKS and Key Vault for the API key. The pipeline would sign in with a short-lived token instead of a stored password. With more teams or clusters, I would let a tool such as Argo CD pull changes from git, so that the pipeline needs no access to the cluster.

## 4. How does a rolling update work?

Kubernetes replaces the copies one at a time. The app sets the rule in the Deployment:

```yaml
rollingUpdate: { maxUnavailable: 0, maxSurge: 1 }
```

This means: never fewer copies than normal, and at most one extra. For `stores`:

1. A third pod starts with the new version. The two old ones keep answering.
2. Its readiness check passes once the store data is loaded. Only then does the Service send it questions.
3. One old pod leaves the Service, finishes its open requests and stops.
4. The same happens to the second one.

If the new version never becomes ready, the update stops at step 2 and the old copies keep working. A rollback is the same process with the previous image.

**Measured** on this cluster with [rollout_demo.py](rollout_demo.py), four users asking all the time:

| Change | Requests | Failed |
|---|---|---|
| Update to the new version | 940 | 0 |
| Roll back | 614 | 0 |
| Deploy a version that cannot start | 1,025 | 0 |
| Take it back | 426 | 0 |

**What this needs from the app:**

- **Old and new versions must understand each other**, because both run during an update. Every field added to the messages between `web` and `stores` therefore has a default value.
- **A failed connection must not reach the user.** When a `stores` process crashes, Kubernetes needs a moment to notice. `web` tries again, which cut failures in a crash test from 33 of 1,219 requests to 0 of 1,154.

**Known limit:** `web` runs in one copy because it keeps conversations in memory. Updating it causes no failed requests, but a follow-up question loses its context. Keeping conversations in a shared database such as PostgreSQL would solve this and allow more copies.
