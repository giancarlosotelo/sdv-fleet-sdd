"""Fail if any package imports across a forbidden arrow (see SKILL.md, "Allowed arrows").

Usage: python swe-book-skills/01-architecture/check_deps.py [repo_root]
"""

import ast
import sys
from pathlib import Path

# package -> import prefixes it must not use
FORBIDDEN = {
    "contracts": ["fleet"],
    "fleet.transport": [
        "fleet.vehicle",
        "fleet.cloud",
        "fleet.dashboard",
        "fleet.pipeline",
        "fleet.demo",
    ],
    "fleet.vehicle": ["fleet.cloud", "fleet.dashboard", "fleet.pipeline", "fleet.demo"],
    "fleet.cloud": ["fleet.vehicle", "fleet.dashboard", "fleet.pipeline", "fleet.demo"],
    "fleet.dashboard": [
        "fleet.cloud.storage",
        "fleet.cloud.alerts",
        "fleet.cloud.ingest",
        "fleet.cloud.offline",
        "fleet.cloud.trips",
        "fleet.cloud.analytics",
        "fleet.vehicle",
        "fleet.pipeline",
        "fleet.demo",
    ],
    "fleet.pipeline": ["fleet.cloud", "fleet.vehicle", "fleet.dashboard", "fleet.demo"],
}


def module_name(root: Path, path: Path) -> str:
    rel = (
        path.relative_to(root / "src")
        if path.is_relative_to(root / "src")
        else path.relative_to(root)
    )
    return ".".join(rel.with_suffix("").parts)


def imports(path: Path) -> list[tuple[int, str]]:
    found = []
    for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
        if isinstance(node, ast.Import):
            found += [(node.lineno, a.name) for a in node.names]
        elif isinstance(node, ast.ImportFrom) and node.module and node.level == 0:
            found.append((node.lineno, node.module))
    return found


def is_under(name: str, prefix: str) -> bool:
    return name == prefix or name.startswith(prefix + ".")


def check(root: Path) -> list[str]:
    errors = []
    files = list((root / "src" / "fleet").rglob("*.py")) + list((root / "contracts").rglob("*.py"))
    for path in files:
        mod = module_name(root, path)
        for pkg, banned in FORBIDDEN.items():
            if not is_under(mod, pkg):
                continue
            for line, imported in imports(path):
                for prefix in banned:
                    if is_under(imported, prefix):
                        rel = path.relative_to(root).as_posix()
                        errors.append(f"{rel}:{line}: {pkg} must not import {imported}")
    return errors


def main() -> int:
    root = Path(sys.argv[1]) if len(sys.argv) > 1 else Path(__file__).resolve().parents[2]
    errors = check(root)
    for e in errors:
        print(e)
    print("OK" if not errors else f"{len(errors)} forbidden import(s)")
    return 1 if errors else 0


if __name__ == "__main__":
    sys.exit(main())
