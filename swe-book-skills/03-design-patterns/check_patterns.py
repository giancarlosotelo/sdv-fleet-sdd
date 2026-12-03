"""Flag observer loops that a failing observer can stop, and tests that patch private factories (see SKILL.md).

Usage: python swe-book-skills/03-design-patterns/check_patterns.py [repo_root]
"""

import ast
import sys
from pathlib import Path

OBSERVERS = {"handler", "on_change", "listener", "callback", "on_message"}


def callee(call: ast.Call) -> str:
    f = call.func
    return f.attr if isinstance(f, ast.Attribute) else f.id if isinstance(f, ast.Name) else ""


def catches_everything(node: ast.Try) -> bool:
    return any(
        h.type is None or ast.unparse(h.type) in ("Exception", "BaseException")
        for h in node.handlers
    )


def observer_calls(node: ast.AST, in_loop: bool, guarded: bool, out: list[int]) -> None:
    """Line numbers of awaited observer calls inside a loop and outside a catch-all try."""
    if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.Lambda)) and in_loop:
        return  # a function defined in a loop runs elsewhere
    awaited = node.value if isinstance(node, ast.Await) else None
    if isinstance(awaited, ast.Call) and in_loop and not guarded and callee(awaited) in OBSERVERS:
        out.append(node.lineno)
    loop = in_loop or isinstance(node, (ast.For, ast.AsyncFor, ast.While))
    if isinstance(node, ast.Try):
        inner = guarded or catches_everything(node)
        for child in node.body:
            observer_calls(child, loop, inner, out)
        for child in node.handlers + node.orelse + node.finalbody:
            observer_calls(child, loop, guarded, out)
        return
    for child in ast.iter_child_nodes(node):
        observer_calls(child, loop, guarded, out)


def check_src(path: Path, rel: str) -> list[str]:
    tree = ast.parse(path.read_text(encoding="utf-8"))
    errors = []
    for fn in ast.walk(tree):
        if isinstance(fn, (ast.FunctionDef, ast.AsyncFunctionDef)):
            lines: list[int] = []
            for stmt in fn.body:
                observer_calls(stmt, False, False, lines)
            errors += [
                f"{rel}:{n}: one failing observer stops this loop: catch, log and go on (rule 2)"
                for n in lines
            ]
    return errors


def check_test(path: Path, rel: str) -> list[str]:
    tree = ast.parse(path.read_text(encoding="utf-8"))
    errors = []
    for node in ast.walk(tree):
        if (
            isinstance(node, ast.Call)
            and ast.unparse(node.func).endswith("monkeypatch.setattr")
            and len(node.args) >= 2
            and isinstance(node.args[1], ast.Constant)
            and str(node.args[1].value).startswith("_")
        ):
            errors.append(
                f"{rel}:{node.lineno}: patches private {ast.unparse(node.args[0])}.{node.args[1].value}: "
                "pass a factory instead (rule 3)"
            )
    return errors


def main() -> int:
    root = Path(sys.argv[1]) if len(sys.argv) > 1 else Path(__file__).resolve().parents[2]
    errors = []
    for path in sorted((root / "src" / "fleet").rglob("*.py")):
        errors += check_src(path, path.relative_to(root).as_posix())
    for path in sorted((root / "tests").rglob("test_*.py")):
        errors += check_test(path, path.relative_to(root).as_posix())
    for e in sorted(set(errors)):
        print(e)
    print("OK" if not errors else f"{len(set(errors))} problem(s)")
    return 1 if errors else 0


if __name__ == "__main__":
    sys.exit(main())
