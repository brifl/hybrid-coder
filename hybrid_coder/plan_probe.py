"""Launch the approved Python CLI or inspect editable source in isolation."""

import os
import sys


def unused_parameters(paths):
    """Advisory only. Parse source as data, without importing target modules."""
    import ast
    from pathlib import Path

    for path in paths:
        try:
            tree = ast.parse(Path(path).read_text(encoding="utf-8"))
        except (OSError, SyntaxError, ValueError, RecursionError):
            continue
        for node in ast.walk(tree):
            if not isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                continue
            args = node.args
            params = [a.arg for a in (*args.posonlyargs, *args.args, *args.kwonlyargs)]
            reads = {n.id for n in ast.walk(node) if isinstance(n, ast.Name) and isinstance(n.ctx, ast.Load)}
            unused = [p for p in params if p not in reads and p not in ("self", "cls") and not p.startswith("_")]
            if unused:
                yield f"{path}:{node.lineno} {node.name} never reads {', '.join(unused)}."
            if "start_response" in unused and "environ" in params:
                yield ("For WSGI, call start_response(status, headers) before sending the body. "
                       "The application must return only an iterable of bytes on every path, "
                       "including redirects and errors. Keep internal response tuples inside the app.")


if __name__ == "__main__":
    if sys.argv[1:] == ["--preflight"]:
        print("sandbox ready")
        raise SystemExit
    if sys.argv[1] == "--inspect":
        for note in unused_parameters(sys.argv[2:]):
            print(note)
        raise SystemExit
    os.execv(sys.executable, [sys.executable, "-B", "/target/" + sys.argv[1], *sys.argv[2:]])
