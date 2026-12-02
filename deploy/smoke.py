"""Post-deploy smoke test (specs/v2-devops-plan.md D4): page loads and every van reports live data."""

import json
import sys
import time
import urllib.request

TIMEOUT_S = 180


def check(base: str) -> str | None:
    try:
        with urllib.request.urlopen(f"{base}/", timeout=5) as page:
            if page.status != 200:
                return f"GET / returned {page.status}"
        with urllib.request.urlopen(f"{base}/api/snapshot", timeout=5) as resp:
            vans = json.load(resp)["vehicles"]
    except OSError as ex:
        return f"{base}: {ex}"
    stale = [vid for vid, v in vans.items() if not v["online"] or v["speed_kmh"] is None]
    return f"vans without live telemetry: {stale}" if stale or not vans else None


def main(base: str) -> int:
    deadline = time.monotonic() + TIMEOUT_S
    while (problem := check(base)) and time.monotonic() < deadline:
        print(f"smoke: waiting, {problem}", flush=True)
        time.sleep(5)
    print(f"smoke: FAIL, {problem}" if problem else "smoke: PASS", flush=True)
    return 1 if problem else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1].rstrip("/")))
