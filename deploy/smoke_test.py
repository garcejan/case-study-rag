"""Ask the running cluster real questions. Needs only Python.

    python3 deploy/smoke_test.py [--fixed-date] [URL]

--fixed-date also checks what is only true with the overlay "ci": the saved export and a
fake model.
If the app asks for a login, put it in the variable LOGIN as name:password.
"""

import base64
import json
import os
import sys
import time
import urllib.error
import urllib.request
from typing import Any

args = [arg for arg in sys.argv[1:] if arg != "--fixed-date"]
URL = args[0] if args else "http://localhost:8080"

if login := os.environ.get("LOGIN"):
    opener = urllib.request.build_opener()
    opener.addheaders = [("Authorization", "Basic " + base64.b64encode(login.encode()).decode())]
    urllib.request.install_opener(opener)


def ask(question: str) -> dict[str, Any]:
    request = urllib.request.Request(  # noqa: S310 - the address comes from whoever runs this
        f"{URL}/ask",
        json.dumps({"question": question}).encode(),
        {"Content-Type": "application/json"},
    )
    # A real model may take up to 30 seconds. After that the app answers with cards only.
    with urllib.request.urlopen(request, timeout=40) as response:  # noqa: S310
        answer: dict[str, Any] = json.load(response)
        return answer


def first_answer(question: str) -> dict[str, Any]:
    """The port opens a moment after the pods are ready."""
    for _ in range(30):
        try:
            return ask(question)
        except (urllib.error.URLError, ConnectionError):
            time.sleep(1)
    return ask(question)


def check(what: str, ok: bool, detail: object = "") -> None:
    print("ok  " if ok else "FAIL", what, detail)
    if not ok:
        sys.exit(1)


answer = first_answer("jaké je telefonní číslo pro čestlickou pobočku O2?")
card = answer["cards"][0]
check("phone number of the Čestlice store", card["phone"] == "+420 220 513 272", card["name"])

if "--fixed-date" in sys.argv:
    check("the model wrote the answer", answer["status"] == "answered", answer["answer"])
    card = ask("Do kolika je na Silvestra otevřeno v Čestlicích?")["cards"][0]
    check("closes early on 31 December", card["days"][0]["closes"] == "15:00:00", card["days"])

for path, expected in [("/", "chat.js"), ("/map", "map.js"), ("/stores.json", '"id":"666"')]:
    with urllib.request.urlopen(URL + path, timeout=10) as response:  # noqa: S310
        check(f"{path} works", expected in response.read().decode())

question = "Kdy má otevřeno O2 v Klatovech ve středu?"
# A copy gets its first request up to a few seconds after it is ready.
first_copy = ask(question)["stores"]["pod"]
for _ in range(30):
    if ask(question)["stores"]["pod"] != first_copy:
        break
    time.sleep(0.5)

answers = [ask(question) for _ in range(30)]
check("Klatovy store in all 30 answers", all(a["cards"][0]["id"] == "858" for a in answers))

web = {a["web"]["node"] for a in answers}
stores = {a["stores"]["pod"]: a["stores"]["node"] for a in answers}
check("both copies of stores answered, on different nodes", len(set(stores.values())) == 2, stores)
check("web called a stores pod on another node", bool(set(stores.values()) - web), f"web: {web}")
