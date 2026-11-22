"""Check that a deployed decomposition answers as the starting system does (build specification,
convention 10; DECISIONS 65). Fetches a fixed set of pages that change no data, for the sample
cargos, from whichever system is running behind the router, and compares two such sets.

Usage, from the repository root, with a freshly started system on http://localhost:8080:
    python -m deploy.compare_pages fetch scratch/pages-c3
    python -m deploy.compare_pages diff scratch/pages-c0 scratch/pages-c3
"""
import difflib
import sys
from pathlib import Path

import requests

HOST = "http://localhost:8080/dddsample"
CARGOS = ["ABC123", "JKL567"]

PAGES = [("admin-list", "GET", "/admin/list", None), ("admin-registration", "GET", "/admin/registration", None)]
for c in CARGOS:
    PAGES += [(f"admin-show-{c}", "GET", f"/admin/show?trackingId={c}", None),
              (f"admin-pickNewDestination-{c}", "GET", f"/admin/pickNewDestination?trackingId={c}", None),
              (f"api-track-{c}", "GET", f"/api/track/{c}", None),
              (f"track-{c}", "POST", "/track", {"trackingId": c})]


def fetch(folder):
    out = Path(folder)
    out.mkdir(parents=True, exist_ok=True)
    for name, method, path, form in PAGES:
        r = requests.request(method, HOST + path, data=form, allow_redirects=False, timeout=30)
        (out / f"{name}.txt").write_text(f"status {r.status_code}\n{r.text}", encoding="utf-8")
        print(f"{r.status_code}  {method} {path}")
    print(f"saved {len(PAGES)} pages in {out}")


def diff(first, second):
    same = 0
    for name, method, path, _ in PAGES:
        a = (Path(first) / f"{name}.txt").read_text(encoding="utf-8").splitlines()
        b = (Path(second) / f"{name}.txt").read_text(encoding="utf-8").splitlines()
        if a == b:
            same += 1
            print(f"same       {method} {path}")
            continue
        print(f"DIFFERENT  {method} {path}")
        lines = [l for l in difflib.unified_diff(a, b, first, second, lineterm="", n=0) if not l.startswith(("---", "+++"))]
        for line in lines[:8]:
            print("    " + line[:160])
        if len(lines) > 8:
            print(f"    ... {len(lines) - 8} more lines")
    print(f"{same} of {len(PAGES)} pages the same")


if __name__ == "__main__":
    {"fetch": fetch, "diff": diff}[sys.argv[1]](*sys.argv[2:])
