"""Flag test waits and flaky or uncovered code (see SKILL.md).

Usage:
  python swe-book-skills/04-testing/check_tests.py [repo_root]              rules 1 and 2
  python swe-book-skills/04-testing/check_tests.py --repeat 20 [repo_root]  rule 3
  python swe-book-skills/04-testing/check_tests.py --coverage [repo_root]   rule 8 (needs pytest-cov)
"""

import argparse
import ast
import collections
import json
import multiprocessing as mp
import os
import re
import subprocess
import sys
import tempfile
import time
from pathlib import Path

SLEEPS = ("asyncio.sleep", "time.sleep")
CONDITION_WAITS = ("until", "eventually", "wait_until")
TOTAL_MIN, ADAPTER_MIN = 85.0, 80.0
ADAPTERS = ("transport/zenoh_real.py", "transport/pubsub_real.py", "vehicle/twin_kuksa.py")
STANDIN_RUN = ["tests/integration", "tests/e2e", "-m", "not real"]
NEEDS_BROWSER = (
    "tests/e2e/test_dashboard_smoke.py::test_req111_map_renders_routes_and_vans_without_tiles"
)


def real_sleep(node: ast.AST) -> bool:
    """A wall-clock sleep for more than zero seconds (sleep(0) only yields to the event loop)."""
    call = node.value if isinstance(node, ast.Await) else node
    if not isinstance(call, ast.Call) or ast.unparse(call.func) not in SLEEPS or not call.args:
        return False
    arg = call.args[0]
    return not (isinstance(arg, ast.Constant) and arg.value == 0)


def waits_for_condition(stmt: ast.stmt) -> bool:
    if isinstance(stmt, (ast.For, ast.While)):
        return True
    call = (
        stmt.value.value
        if isinstance(stmt, ast.Expr) and isinstance(stmt.value, ast.Await)
        else None
    )
    return isinstance(call, ast.Call) and ast.unparse(call.func) in CONDITION_WAITS


def wait_loop(node: ast.AST) -> bool:
    """A loop that sleeps and stops on a check: a hand-written condition wait."""
    if not isinstance(node, (ast.For, ast.While)):
        return False
    inner = list(ast.walk(node))
    return any(real_sleep(n) for n in inner) and any(
        isinstance(n, (ast.Break, ast.Return)) for n in inner
    )


def check_body(body: list[ast.stmt], rel: str, errors: list[str]) -> None:
    prev = None
    for stmt in body:
        if wait_loop(stmt):
            errors.append(
                f"{rel}:{stmt.lineno}: hand-written wait loop: use the shared wait_until (rule 2)"
            )
        elif isinstance(stmt, ast.Expr) and real_sleep(stmt.value):
            quiet = prev is not None and waits_for_condition(prev)
            if not quiet:
                errors.append(
                    f"{rel}:{stmt.lineno}: {ast.unparse(stmt.value)} waits a fixed time for a result (rule 1)"
                )
        elif not isinstance(stmt, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            # with / try / if blocks: look inside, but not into nested functions or classes.
            blocks = [getattr(stmt, f, []) for f in ("body", "orelse", "finalbody")]
            blocks += [h.body for h in getattr(stmt, "handlers", [])]
            for block in blocks:
                check_body(block, rel, errors)
        prev = stmt


def check_file(path: Path, rel: str) -> list[str]:
    tree = ast.parse(path.read_text(encoding="utf-8"))
    errors: list[str] = []
    # Module-level functions only: sleeps inside stand-in classes simulate a slow service on purpose.
    for node in tree.body:
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            check_body(node.body, rel, errors)
    return errors


def static(root: Path) -> list[str]:
    files = [p for p in (root / "tests").rglob("test_*.py") if "harness" not in p.parts]
    errors: list[str] = []
    for path in sorted(files):
        errors += check_file(path, path.relative_to(root).as_posix())
    return errors


def burn() -> None:
    while True:
        pass


def repeat(root: Path, runs: int) -> list[str]:
    burners = [
        mp.Process(target=burn, daemon=True) for _ in range(max((os.cpu_count() or 2) - 1, 1))
    ]
    for b in burners:
        b.start()
    fails, start = collections.Counter(), time.time()
    try:
        for i in range(runs):
            r = subprocess.run(
                [
                    sys.executable,
                    "-m",
                    "pytest",
                    *STANDIN_RUN,
                    "-q",
                    "-rf",
                    "-p",
                    "no:cacheprovider",
                    "--deselect",
                    NEEDS_BROWSER,
                ],
                cwd=root,
                capture_output=True,
                check=False,
                text=True,
            )
            fails.update(re.findall(r"^FAILED (?:\[\w+\] )?(\S+)", r.stdout, re.MULTILINE))
            last = r.stdout.strip().splitlines()[-1] if r.stdout.strip() else r.stderr[-200:]
            print(f"run {i + 1}/{runs}: {last}", flush=True)
    finally:
        for b in burners:
            b.terminate()
    print(f"{runs} runs, {len(burners)} CPUs busy, {time.time() - start:.0f} s")
    return [
        f"{test}: failed {n}/{runs} ({100 * n / runs:.0f} %): flaky (rule 3)"
        for test, n in fails.most_common()
    ]


def coverage(root: Path) -> list[str]:
    try:
        import pytest_cov  # noqa: F401
    except ImportError:
        return [
            "pytest-cov is not installed; it is a new dependency, so ask the team first (rule 8)"
        ]
    report = Path(tempfile.mkdtemp()) / "coverage.json"
    args = [
        sys.executable,
        "-m",
        "pytest",
        "-q",
        "-m",
        "not real",
        "-p",
        "no:cacheprovider",
        "--cov=src/fleet",
        "--cov-branch",
        f"--cov-report=json:{report}",
        "--deselect",
        NEEDS_BROWSER,
    ]
    try:
        import apache_beam  # noqa: F401

        skipped = None
    except ImportError:
        skipped = "/pipeline/"  # its tests need apache_beam (the .venv-pipeline environment)
        args.append("--ignore=tests/pipeline")
    env = {**os.environ, "COVERAGE_FILE": str(report.with_suffix(""))}
    subprocess.run(args, cwd=root, capture_output=True, text=True, check=False, env=env)
    data = json.loads(report.read_text())
    errors = []
    counted = [
        f["summary"]
        for n, f in data["files"].items()
        if not (skipped and skipped in n.replace("\\", "/"))
    ]
    hit = sum(s["covered_lines"] + s["covered_branches"] for s in counted)
    total = 100 * hit / max(sum(s["num_statements"] + s["num_branches"] for s in counted), 1)
    note = " (src/fleet/pipeline left out: apache_beam is not installed here)" if skipped else ""
    print(f"total coverage {total:.0f} %, statements and branches{note}")
    if total < TOTAL_MIN:
        errors.append(f"total coverage {total:.0f} % is under {TOTAL_MIN:.0f} % (rule 8)")
    for name, info in sorted(data["files"].items()):
        rel = name.replace("\\", "/")
        if rel.endswith(ADAPTERS):
            pct = info["summary"]["percent_covered"]
            if pct < ADAPTER_MIN:
                errors.append(
                    f"{rel}: {pct:.0f} % covered, under {ADAPTER_MIN:.0f} %; "
                    f"lines no test runs: {ranges(info['missing_lines'])} (rule 8)"
                )
    return errors


def ranges(lines: list[int]) -> str:
    """[33, 34, 35, 48] -> '33-35, 48'"""
    out: list[list[int]] = []
    for n in lines:
        if out and n <= out[-1][1] + 3:  # small gaps are blank lines or comments
            out[-1][1] = n
        else:
            out.append([n, n])
    return ", ".join(f"{a}-{b}" if a != b else str(a) for a, b in out)


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("root", nargs="?", default=Path(__file__).resolve().parents[2], type=Path)
    parser.add_argument("--repeat", type=int, metavar="N")
    parser.add_argument("--coverage", action="store_true")
    args = parser.parse_args()
    if args.repeat:
        errors = repeat(args.root, args.repeat)
    elif args.coverage:
        errors = coverage(args.root)
    else:
        errors = static(args.root)
    for e in errors:
        print(e)
    print("OK" if not errors else f"{len(errors)} problem(s)")
    return 1 if errors else 0


if __name__ == "__main__":
    sys.exit(main())
