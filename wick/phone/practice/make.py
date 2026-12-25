"""Makes the program of the practice edition out of the companion: python make.py FOLDER [--store]

The edition for the app stores has pretend money only. What could reach a broker, an exchange, an AI or a code is not switched off but left out:
the files in parts/ take the place of those modules, and the pieces named below are cut out of the others. If a piece is not found, or a
word of FORBIDDEN is left over, nothing is made. The name, the publisher and the addresses are all in edition.json
(and edition.private.json).
"""
from __future__ import annotations

import ast
import json
import re
import shutil
import sys
from pathlib import Path
from typing import Any

HERE = Path(__file__).resolve().parent
FULL = HERE.parents[1] / "companion" / "wick_companion"
LEFT_OUT = ("__main__.py", "horizonlab.py", "six.py", "trend.py", "dock.py", "__pycache__")
FORBIDDEN = re.compile(r"alpaca|oanda|binance|kraken|freqtrade|jesse|ntfy|wick-plus|wick plus|real money|\bOG\b|GPL|apca", re.I)
NO_ROBOT = re.compile(r"\brobot", re.I)               # only in the page: the program keeps some of these names inside

class Changed(SystemExit):
    pass


def swap(text: str, old: str, new: str = "") -> str:
    """Exactly one place, or nobody knows any more what this file says."""
    if (n := text.count(old)) != 1:
        raise Changed(f"make.py: found {n} times instead of once: {old[:90]}")
    return text.replace(old, new)


class _Cut(ast.NodeTransformer):
    def __init__(self, methods: tuple[str, ...], functions: tuple[str, ...], actions: tuple[str, ...]):
        self.drop, self.actions, self.found = {*methods, *functions}, actions, set()

    def visit_FunctionDef(self, x: ast.FunctionDef) -> ast.AST | None:
        if x.name in self.drop:
            self.found.add(x.name)
            return None
        return self.generic_visit(x)

    def visit_ClassDef(self, x: ast.ClassDef) -> ast.AST | None:
        return self.visit_FunctionDef(x)

    def visit_If(self, x: ast.If) -> Any:
        self.generic_visit(x)
        t = x.test
        if isinstance(t, ast.Compare) and isinstance(t.left, ast.Name) and t.left.id == "a" and isinstance(t.ops[0], ast.Eq) and (v := getattr(t.comparators[0], "value", None)) in self.actions:
            self.found.add(v)
            return x.orelse                             # the next answer takes its place
        return x


def cut_python(text: str, *, methods: tuple[str, ...] = (), functions: tuple[str, ...] = (), actions: tuple[str, ...] = ()) -> str:
    """Leaves out methods, functions, classes, and the answers to actions of the page. Notes for programmers go too."""
    c = _Cut(methods, functions, actions)
    tree = c.visit(ast.parse(text))
    if missing := {*methods, *functions, *actions} - c.found:
        raise Changed(f"make.py: not found: {', '.join(sorted(missing))}")
    for x in ast.walk(tree):
        if isinstance(x, (ast.Module, ast.FunctionDef, ast.ClassDef)) and ast.get_docstring(x) is not None:
            x.body = x.body[1:] or [ast.Pass()]
    return ast.unparse(ast.fix_missing_locations(tree)) + "\n"


def cut_script(text: str, names: tuple[str, ...]) -> str:
    """Leaves out functions and constants at the start of a line, up to the line that ends them."""
    for n in names:
        m = list(re.finditer(rf"^(?:function {n}\(.*?^}}\n|const {n} = .*?;\n(?=\S|\n))", text, re.S | re.M))
        if len(m) != 1:
            raise Changed(f"make.py: found {len(m)} times instead of once: {n}")
        text = text[:m[0].start()] + text[m[0].end():]
    return text


def line(text: str, start: str, new: str | None = None) -> str:
    """Another line, or none, in place of the one line that starts like this."""
    m = list(re.finditer(rf"^{re.escape(start)}.*\n", text, re.M))
    if len(m) != 1:
        raise Changed(f"make.py: found {len(m)} lines instead of one: {start[:90]}")
    return text[:m[0].start()] + ("" if new is None else new + "\n") + text[m[0].end():]


def cut_page(text: str, name: str) -> str:
    """Leaves out one page of the menu."""
    m = list(re.finditer(rf'^  "{re.escape(name)}": \(\) => .*?(?=^  "|^}};)', text, re.S | re.M))
    if len(m) != 1:
        raise Changed(f"make.py: found {len(m)} times instead of once: page {name}")
    return text[:m[0].start()] + text[m[0].end():]


def make(out: Path, store: bool = False) -> dict[str, str]:
    e = json.loads((HERE / "edition.json").read_text(encoding="utf-8"))
    if (f := HERE / "edition.private.json").exists():       # what the owner has not made public yet. Git leaves it out
        e |= json.loads(f.read_text(encoding="utf-8"))
    if store and (missing := [k for k, v in e.items() if not v]):
        raise SystemExit(f"Not ready for a store. edition.json lacks: {', '.join(missing)}")
    app = out / "wick_companion"
    shutil.rmtree(app, ignore_errors=True)
    shutil.copytree(FULL, app, ignore=shutil.ignore_patterns(*LEFT_OUT))
    for f in (HERE / "parts").glob("*.py"):
        shutil.copy(f, app / f.name)
    shutil.copy(HERE / "web" / "terms.js", app / "web" / "terms.js")
    sys.modules.setdefault("make", sys.modules[__name__])
    sys.path.insert(0, str(HERE))
    import cuts
    for f in sorted([*app.glob("*.py"), *app.glob("web/*.*")]):
        t = getattr(cuts, f.stem + "_" + f.suffix[1:], lambda t: t)(f.read_text(encoding="utf-8"))
        f.write_text(cut_python(t) if f.suffix == ".py" else t, encoding="utf-8")
    contact = f"Email: {e['email']}" if e["email"] else "Contact: see the app's page in the App Store."
    for f in sorted(app.rglob("*")):
        if f.suffix not in (".py", ".js", ".html", ".css"):
            continue
        t = f.read_text(encoding="utf-8")
        if f.name == "terms.js":
            for k, v in {**e, "contact": contact, "date": e["date"] or "Draft, not in force yet", "publisher": e["publisher"] or "the publisher named in the App Store", "place": e["place"] or "the publisher's home state"}.items():
                t = t.replace("{" + k + "}", v)
        if e["name"] != "Wick":
            t = re.sub(r"\bWick\b", e["name"], t)
        if left := [f"{f.name}:{n}: {s.strip()[:160]}" for n, s in enumerate(t.splitlines(), 1) if FORBIDDEN.search(s) or f.suffix != ".py" and NO_ROBOT.search(s)]:
            raise Changed("make.py: this must not be in the practice edition:\n" + "\n".join(left))
        f.write_text(t, encoding="utf-8")
    return e


if __name__ == "__main__":
    where = Path(sys.argv[1])
    made = make(where, "--store" in sys.argv)
    print(f"WICK_BUNDLE = {made['bundle']}\nWICK_NAME = {made['name']}\nWICK_DEVICES = 1")
