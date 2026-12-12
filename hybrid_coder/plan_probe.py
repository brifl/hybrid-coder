"""Launch the approved Python CLI or inspect editable source in isolation."""

import os
import sys


def interface_notes(paths):
    """Advisory only. Parse source as data, without importing target modules."""
    import ast
    from pathlib import Path

    for path in paths:
        try:
            tree = ast.parse(Path(path).read_text(encoding="utf-8"))
        except (OSError, SyntaxError, ValueError, RecursionError):
            continue
        functions = [n for n in ast.walk(tree) if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef))]
        if any(a.arg == "start_response" for fn in functions for a in (*fn.args.posonlyargs, *fn.args.args)):
            for node in ast.walk(tree):
                if not isinstance(node, ast.Return) or not isinstance(node.value, ast.Tuple) or len(node.value.elts) != 3:
                    continue
                body = node.value.elts[2]
                encoded = isinstance(body, ast.Call) and isinstance(body.func, ast.Attribute) and body.func.attr == "encode"
                if encoded or (isinstance(body, ast.Constant) and isinstance(body.value, bytes)):
                    yield (f"{path}:{node.lineno} returns a tuple with raw bytes in the body slot. "
                           "If passed through to WSGI, the body must be an iterable of byte chunks, e.g. [data].")
        for node in functions:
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
        for note in interface_notes(sys.argv[2:]):
            print(note)
        raise SystemExit
    os.execv(sys.executable, [sys.executable, "-B", "/target/" + sys.argv[1], *sys.argv[2:]])
