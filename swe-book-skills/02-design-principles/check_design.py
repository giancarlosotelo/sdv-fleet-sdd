"""Flag big classes and access to other objects' private attributes (see SKILL.md).

Usage: python swe-book-skills/02-design-principles/check_design.py [repo_root]
"""

import ast
import sys
from pathlib import Path

MAX_METHODS = 12


def is_protocol(cls: ast.ClassDef) -> bool:
    return any(ast.unparse(b) in ("Protocol", "typing.Protocol") for b in cls.bases)


def check_file(path: Path, rel: str) -> list[str]:
    tree = ast.parse(path.read_text(encoding="utf-8"))
    errors = []
    for node in ast.walk(tree):
        if isinstance(node, ast.ClassDef) and not is_protocol(node):
            methods = [
                m for m in node.body if isinstance(m, (ast.FunctionDef, ast.AsyncFunctionDef))
            ]
            if len(methods) > MAX_METHODS:
                errors.append(
                    f"{rel}:{node.lineno}: class {node.name} has {len(methods)} methods "
                    f"(> {MAX_METHODS}): one responsibility?"
                )
        if isinstance(node, ast.Attribute):
            name = node.attr
            private = name.startswith("_") and not name.startswith("__")
            own = isinstance(node.value, ast.Name) and node.value.id in ("self", "cls")
            if private and not own:
                errors.append(
                    f"{rel}:{node.lineno}: {ast.unparse(node)} reaches into a private attribute"
                )
    return errors


def main() -> int:
    root = Path(sys.argv[1]) if len(sys.argv) > 1 else Path(__file__).resolve().parents[2]
    files = list((root / "src" / "fleet").rglob("*.py")) + list((root / "contracts").rglob("*.py"))
    errors = []
    for path in sorted(files):
        errors += check_file(path, path.relative_to(root).as_posix())
    for e in errors:
        print(e)
    print("OK" if not errors else f"{len(errors)} problem(s)")
    return 1 if errors else 0


if __name__ == "__main__":
    sys.exit(main())
