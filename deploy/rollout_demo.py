"""Update the running app, roll it back and try a broken version, all under steady traffic.

    python3 deploy/rollout_demo.py [OLD_IMAGE NEW_IMAGE]

Without images it takes the last two published versions of master. Images you name must be in
the local Docker. Needs the local cluster and only Python. It uses the fake model and the saved
export, so it needs no key and spends no quota. At the end the cluster runs NEW_IMAGE with live
data again. Exits with 1 if any request failed.
"""

import json
import subprocess
import sys
import threading
import time
import urllib.error
import urllib.request
from collections import Counter
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Self

URL = "http://localhost:8080/ask"
QUESTION = "Kdy má otevřeno O2 v Klatovech ve středu?"
KLATOVY = "858"
USERS = 4  # ask at the same time
PAUSE = 0.05  # seconds between two questions of one user
AFTER = 8  # seconds to keep asking after a change, while the old pods shut down
DEPLOY = Path(__file__).with_name("deploy.sh")
KUBECTL = ["kubectl", "--context", "kind-o2-stores", "-n", "o2-assistant"]


@dataclass(frozen=True)
class Result:
    at: float
    seconds: float
    stores: str = ""  # version of the pod that answered, as Kubernetes names it
    error: str = ""


def ask() -> Result:
    request = urllib.request.Request(
        URL, json.dumps({"question": QUESTION}).encode(), {"Content-Type": "application/json"}
    )
    started = time.monotonic()
    pod = error = ""
    try:
        with urllib.request.urlopen(request, timeout=10) as response:  # noqa: S310
            answer = json.load(response)
        pod = answer["stores"]["pod"]
        cards = [card["id"] for card in answer["cards"]]
        if cards != [KLATOVY]:
            error = f"wrong stores {cards} from {answer['web']['pod']} and {pod}"
    except urllib.error.HTTPError as failed:
        error = f"{failed.code} {failed.read().decode()[:100]}"
    except (OSError, ValueError, KeyError) as failed:
        error = repr(failed)
    now = time.monotonic()
    return Result(now, now - started, version(pod), error)


def version(pod: str) -> str:
    """ "stores-7968b8dc8d-kcm77" -> "7968b8dc8d", which is the same for all pods of a version."""
    return pod.split("-")[1] if pod else ""


class Traffic:
    def __init__(self) -> None:
        self.results: list[Result] = []
        self._stop = threading.Event()
        self._users = [threading.Thread(target=self._ask, daemon=True) for _ in range(USERS)]

    def __enter__(self) -> Self:
        for user in self._users:
            user.start()
        return self

    def __exit__(self, *_: object) -> None:
        self._stop.set()
        for user in self._users:
            user.join()

    def _ask(self) -> None:
        while not self._stop.is_set():
            self.results.append(ask())
            time.sleep(PAUSE)


def run(*command: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(command, check=False, capture_output=True, text=True)  # noqa: S603


def kubectl(*args: str) -> subprocess.CompletedProcess[str]:
    return run(*KUBECTL, *args)


def deploy(image: str, overlay: str) -> bool:
    done = run(str(DEPLOY), image, overlay)
    if done.returncode:
        print(done.stdout[-3000:], done.stderr[-3000:])
    return done.returncode == 0


def published() -> list[str]:
    """Download the last two versions of master. Each merge publishes one, named by its commit."""
    git = ["git", "-C", str(DEPLOY.parent), "log", "--first-parent", "--format=%H", "-2"]
    commits = run(*git, "origin/master").stdout.split()
    images = [f"ghcr.io/garcejan/case-study-rag:{commit}" for commit in reversed(commits)]
    for image in images:
        done = run("docker", "pull", "--quiet", image)
        if done.returncode:
            sys.exit(f"Could not download {image}: {done.stderr}")
    return images


def running() -> str:
    """The version of `stores` that Kubernetes should be running now."""
    pods = json.loads(kubectl("get", "pods", "-l", "app=stores", "-o", "json").stdout)["items"]
    newest = max(pods, key=lambda pod: str(pod["metadata"]["creationTimestamp"]))
    return str(newest["metadata"]["labels"]["pod-template-hash"])


def wait_for_old_pods() -> None:
    while len(kubectl("get", "pods", "-o", "name").stdout.split()) != 3:
        time.sleep(1)


def phase(title: str, traffic: Traffic, change: Callable[[], bool], names: dict[str, str]) -> bool:
    """Make a change while the traffic runs. Shows which version of `stores` answered."""
    print(f"\n{title}")
    first = seen = len(traffic.results)
    outcome: list[bool] = []
    worker = threading.Thread(target=lambda: outcome.append(change()))
    started = time.monotonic()
    worker.start()
    end = float("inf")
    while time.monotonic() < end:
        time.sleep(2)
        new, seen = traffic.results[seen:], len(traffic.results)
        answered = Counter(names.get(r.stores, "new") for r in new if not r.error)
        failed = sum(bool(r.error) for r in new)
        shown = "  ".join(f"{name} {answered[name]:4}" for name in ("old", "new"))
        print(f"  {time.monotonic() - started:3.0f} s   answered by {shown}   failed {failed}")
        if not worker.is_alive() and end == float("inf"):
            print("        the change is finished; old pods shut down")
            end = time.monotonic() + AFTER
    results = traffic.results[first:]
    errors = [r for r in results if r.error]
    slowest = max(r.seconds for r in results)
    print(f"  {len(results)} requests, {len(errors)} failed, slowest {slowest:.1f} s")
    for error, count in Counter(r.error for r in errors).most_common(3):
        when = next(r.at for r in errors if r.error == error) - started
        print(f"  FAILED {count}x, first after {when:.1f} s: {error}")
    return bool(outcome and outcome[0]) and not errors


def break_stores() -> bool:
    """Deploy a version that cannot start. True if Kubernetes did not let it replace the old one."""
    kubectl("set", "env", "deployment/stores", "SNAPSHOT=/missing.json")
    stuck = kubectl("rollout", "status", "deployment/stores", "--timeout=15s").returncode != 0
    print(kubectl("get", "pods", "-l", "app=stores").stdout.rstrip())
    return stuck


def undo() -> bool:
    kubectl("rollout", "undo", "deployment/stores")
    done = kubectl("rollout", "status", "deployment/stores", "--timeout=60s")
    return done.returncode == 0


def main() -> int:
    if len(sys.argv) not in (1, 3):
        sys.exit(__doc__)
    old, new = sys.argv[1:] or published()
    print(f"old: {old}\nnew: {new}\nStarting with the old version ...")
    if not deploy(old, "ci"):
        return 1
    wait_for_old_pods()  # before any traffic, so that no question reaches a paid model
    names = {running(): "old"}
    with Traffic() as traffic:
        time.sleep(1)
        good = [
            phase("1. Update to the new version", traffic, lambda: deploy(new, "ci"), names),
            phase("2. Roll back to the old version", traffic, lambda: deploy(old, "ci"), names),
            phase("3. Deploy a version that cannot start", traffic, break_stores, names),
            phase("4. Take it back", traffic, undo, names),
        ]
    print("\nGoing back to the new version with live data ...")
    good.append(deploy(new, "local"))
    total = len(traffic.results)
    failed = sum(bool(r.error) for r in traffic.results)
    print(f"\n{total} requests, {failed} failed. {'All good.' if all(good) else 'NOT GOOD.'}")
    return 0 if all(good) else 1


if __name__ == "__main__":
    sys.exit(main())
