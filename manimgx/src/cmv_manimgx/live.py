"""Live objects: what a film's viewer recomputes by dragging a slider, while the film is paused.

    from cmv_manimgx import live, slider

    a = ValueTracker(1)
    slider(a, 0.25, 2.5, label="a")
    graph = always_redraw(lambda: axes.plot(lambda x: a.get_value() * np.sin(x)))
    live(graph, axes=axes, y="a*sin(x)", x=(-4, 4))

Python can't ship with a film, so each live object says what it draws again as expressions in a
small math language, which the exporter parses into trees for the header (cmv.py): Python-style
infix (+ - * / ^ or **, unary minus, parentheses), numbers, pi, e, Capy's functions
(cmv.FUNCTIONS), the kind's own variable and the names of sliders declared before it.

    live(dot, axes=axes, at=("1", "a*sin(1)"))                         a point
    live(graph, axes=axes, y="a*sin(x)", x=(-4, 4), samples=600)       a graph y = f(x)
    live(curve, axes=axes, xy=("cos(3*t+a)", "sin(2*t)"), t=(0, TAU))  a parametric curve
    live(area, axes=axes, area="a*sin(x)", x=(-2, 2))                  the area under a graph
    live(rects, axes=axes, riemann="a*sin(x)", x=(-2, 2), n="floor(4*a)+2", rule="left")
    live(level, axes=axes, implicit="x^2+y^2-a", x=(-3, 3), y=(-2, 2), grid=(160, 120))
    live(field, axes=None, field=("-y", "a*x"), x=(-4, 4), y=(-3, 3), arrows=(9, 7))
    live(lines, axes=None, stream=("-y", "a*x"), x=(-4, 4), y=(-3, 3), lines=(9, 7),
         box=(-7, 7, -6, 6))
    live(surf, axes=axes3d, z="a*sin(x)*cos(y)", x=(-3, 3), y=(-3, 3), colormap=(-1, 1))
    live(strip, axes=axes3d, xyz=("cos(u)", "sin(u)", "a*v"), u=(0, TAU), v=(-1, 1))
    live(tree, lsystem={"axiom": "F", "rules": {"F": "F[+F]F[-F]F"}, "angle": "25+10*a",
                        "depth": "4", "step": "0.5^d"})                an L-system (designs.py)
    live(fern, ifs={"maps": [[...six expressions...], ...], "weights": [...]})  an IFS

A field (an ArrowVectorField), streamlines (StreamLines, noise_factor=0) or a parametric
surface without axes is in scene units, as ManimGX's fields are; on axes, in theirs. Their arrows' length, tip and width
are ManimGX's unless given (length= an expression of r, the vector's length in scene units).
A surface is a Surface on ThreeDAxes, painted one colour or by height (set_fill_by_value of z:
pass its colorscale's [lo, hi] as colormap=); Capy draws it as a plain mesh on its grid
(by default the Surface's resolution), without its faces' edges.

A slider and the live objects that use it belong to the section they are declared in. As that
section ends, the exporter takes each slider's value (the film stops there), the axes' map from
`axes.c2p`, and checks every live object against the scene: at 5 values across each of its
sliders' ranges (the tracker set to it and the scene's updaters run) the mobject's points must
be within 1% of the axes' size of the expression's, through the map. Then the trackers are put
back. A live object that disagrees with its expression fails the export, with its name.
"""

import re
import sys
from collections.abc import Sequence

import numpy as np
from manimgx import Mobject

from . import cmv, designs, styles
from .interactive import TAG, add, tag
from .styles import gradient, number

__all__ = ["gradient", "live", "slider"]

SLIDERS: list[dict] = []  # declared, in order: {"tracker", "entry", "done"}
LIVES: list[dict] = []  # {"mob", "axes", "entry", "uses", "name", "done"}
SAMPLES = {"graph": 600, "curve": 600, "area": 400}
IMPLICIT_GRID = (
    160,
    120,
)  # pending Epo's sign-off: the report's 0.05 step on an 8×6 box
# ManimGX's own: ArrowVectorField's length_func, an Arrow's tip and stroke (scene units),
# StreamLines' dt and virtual_time
LENGTH = "0.45/(1+exp(-r))"
TIP, WIDTH = 0.35, 0.06
DT, VIRTUAL_TIME = 0.05, 3
VALUES = 5  # the values of each slider a live object is checked at
TOLERANCE = 0.01  # of the axes' size


# ── the expression language ─────────────────────────────────────────────────────────────────
TOKEN = re.compile(
    r"\s*(?:(?P<num>(?:\d+\.?\d*|\.\d+)(?:[eE][+-]?\d+)?)|(?P<name>[A-Za-z_]\w*)"
    r"|(?P<op>\*\*|[-+*/^(),]))"
)
BINARY = {"+": 10, "-": 10, "*": 20, "/": 20, "^": 40, "**": 40}
UNARY = 30  # binds looser than ^: -x^2 is -(x^2)
LONGEST = 4096  # characters in an expression
NESTING = 64  # parentheses, unary signs and powers within one another, while parsing


def parse(text: str, names: Sequence[str], functions: dict = cmv.FUNCTIONS, most=None):
    """The tree of expression `text`, which may use `names` (and pi, e) and call `functions`
    (an iterate fractal's complex ones, at most `most` nodes); ValueError if it isn't one, or
    is past the caps."""
    if not isinstance(text, str):
        if isinstance(text, (int, float)) and not isinstance(text, bool):
            text = repr(float(text)) if isinstance(text, float) else str(text)
        else:
            raise TypeError(f"an expression is a string, not {text!r}")
    if len(text) > LONGEST:
        raise ValueError(f"an expression is at most {LONGEST} characters")
    tokens, at = [], 0
    while at < len(text.rstrip()):
        m = TOKEN.match(text, at)
        if not m:
            raise ValueError(f"{text!r}: unexpected {text[at:].strip()[:1]!r}")
        tokens.append((m.lastgroup, m.group(m.lastgroup)))
        at = m.end()
    tokens.append(("end", ""))
    pos, depth, grouped = 0, 0, set()

    def peek():
        return tokens[pos]

    def take():
        nonlocal pos
        pos += 1
        return tokens[pos - 1]

    def expect(op):
        kind, value = take()
        if value != op or kind != "op":
            raise ValueError(f"{text!r}: expected {op!r}, found {value or 'the end'!r}")

    def expression(rbp: int):
        nonlocal depth
        depth += 1
        if depth > NESTING:
            raise ValueError(f"{text!r} is nested too deep")
        left = prefix(take())
        while True:
            kind, op = peek()
            if kind == "op" and op in BINARY:
                bp = BINARY[op]
                if bp <= rbp:
                    break
                take()
                right = expression(bp - 1 if bp == 40 else bp)  # powers to the right
                op = "^" if op == "**" else op
                if (
                    op in ("+", "*")
                    and isinstance(left, list)
                    and left[0] == op
                    and id(left) not in grouped
                ):
                    left = [*left, right]  # a + b + c: one node
                else:
                    left = [op, left, right]
            elif kind in ("num", "name") or (kind == "op" and op == "("):
                raise ValueError(f"{text!r}: an operator is missing before {op!r}")
            else:
                break
        depth -= 1
        return left

    def prefix(token):
        kind, value = token
        if kind == "num":
            n = float(value) if any(c in value for c in ".eE") else int(value)
            if not cmv._number(n):
                raise ValueError(f"{text!r}: {value} is not a finite number")
            return n
        if kind == "name":
            if value in functions:
                expect("(")
                args = [expression(0)]
                while peek() == ("op", ","):
                    take()
                    args.append(expression(0))
                expect(")")
                if len(args) != functions[value]:
                    raise ValueError(
                        f"{text!r}: {value} takes {functions[value]} argument(s), not {len(args)}"
                    )
                return [value, *args]
            if peek() == ("op", "("):
                raise ValueError(f"{text!r}: {value!r} is not a function it may call")
            if value not in names and value not in cmv.CONSTANTS:
                may = ", ".join([*names, *cmv.CONSTANTS])
                raise ValueError(
                    f"{text!r}: {value!r} is not a name it may use ({may})"
                )
            return value
        if kind == "op" and value == "(":
            inner = expression(0)
            expect(")")
            if isinstance(inner, list):
                grouped.add(id(inner))
            return inner
        if kind == "op" and value in "+-":
            operand = expression(UNARY)
            if value == "+":
                return operand
            if cmv._number(operand):
                return -operand
            return ["neg", operand]
        raise ValueError(f"{text!r}: unexpected {value or 'end'!r}")

    tree = expression(0)
    if peek()[0] != "end":
        raise ValueError(f"{text!r}: unexpected {peek()[1]!r}")
    try:
        cmv.check_tree(tree, names, repr(text), functions, most)
    except cmv.Invalid as e:
        raise ValueError(str(e)) from None
    return tree


CALLS = {
    "sin": np.sin,
    "cos": np.cos,
    "tan": np.tan,
    "asin": np.arcsin,
    "acos": np.arccos,
    "atan": np.arctan,
    "sinh": np.sinh,
    "cosh": np.cosh,
    "tanh": np.tanh,
    "exp": np.exp,
    "ln": np.log,
    "log": np.log10,
    "sqrt": np.sqrt,
    "abs": np.abs,
    "floor": np.floor,
    "ceil": np.ceil,
    "sign": np.sign,
    "atan2": np.arctan2,
    "pow": np.power,
    "min": np.minimum,
    "max": np.maximum,
}


def evaluate(tree, env: dict) -> np.ndarray:
    """A tree's value (arrays broadcast), NaN where it has none."""
    with np.errstate(all="ignore"):
        v = np.asarray(_eval(tree, env), float)
    return np.where(np.isfinite(v), v, np.nan)


def _eval(node, env):
    if isinstance(node, str):
        return {"pi": np.pi, "e": np.e}.get(node, env.get(node))
    if not isinstance(node, list):
        return float(node)
    op, args = node[0], [_eval(a, env) for a in node[1:]]
    if op == "+":
        return sum(args[1:], args[0])
    if op == "*":
        out = args[0]
        for a in args[1:]:
            out = out * a
        return out
    if op == "-":
        return args[0] - args[1]
    if op == "/":
        return np.divide(args[0], args[1])
    if op == "^":
        return np.power(np.asarray(args[0], float), args[1])
    if op == "neg":
        return -args[0]
    return CALLS[op](*args)


# ── declaring ───────────────────────────────────────────────────────────────────────────────
def caller() -> str:
    """Where in the scene file the declaring call is (file:line)."""
    f = sys._getframe(2)
    return f"{f.f_code.co_filename.rsplit('/', 1)[-1]}:{f.f_lineno}"


def slider(
    tracker,
    min: float,
    max: float,
    label: str | None = None,
    digits: int = 2,
    name: str | None = None,
):
    """Declare a slider on `tracker` (a ValueTracker): the viewer drags it between `min` and
    `max`, and live objects that use its `name` (by default its label) follow. Returns the
    tracker."""
    if not hasattr(tracker, "get_value"):
        raise ValueError("a slider is declared on a ValueTracker")
    name = name if name is not None else label
    label = label if label is not None else name
    if not (
        isinstance(name, str) and cmv.NAME.fullmatch(name) and name not in cmv.RESERVED
    ):
        raise ValueError(
            f"slider {name!r}: a name is a lowercase letter, then up to 15 lowercase letters, "
            "digits or _, and not x, y, t, pi, e, neg or a function (pass name=… if the label isn't one)"
        )
    if any(s["entry"]["name"] == name for s in SLIDERS):
        raise ValueError(f"slider {name!r} is declared twice")
    if len(SLIDERS) >= cmv.LIVE["sliders"]:
        raise ValueError(f"a film has at most {cmv.LIVE['sliders']} sliders")
    if len(label) > 40:
        raise ValueError(f"slider {name!r}: its label is at most 40 characters")
    lo, hi = number(min), number(max)
    if not lo < hi:
        raise ValueError(f"slider {name!r}: min < max")
    if not (
        isinstance(digits, int) and not isinstance(digits, bool) and 0 <= digits <= 6
    ):
        raise ValueError(f"slider {name!r}: digits are 0 to 6")
    entry = {
        "name": name,
        "label": label,
        "min": lo,
        "max": hi,
        "value": None,
        "digits": digits,
    }
    SLIDERS.append({"tracker": tracker, "entry": entry, "done": False})
    return tracker


def live(
    mobject: Mobject,
    *,
    axes=None,
    at: Sequence[str] | None = None,
    y: str | None = None,
    xy: Sequence[str] | None = None,
    area: str | None = None,
    riemann: str | None = None,
    implicit: str | None = None,
    field: Sequence[str] | None = None,
    stream: Sequence[str] | None = None,
    z: str | None = None,
    xyz: Sequence[str] | None = None,
    x: Sequence[float] | None = None,
    t: Sequence[float] | None = None,
    u: Sequence[float] | None = None,
    v: Sequence[float] | None = None,
    n: str | int | None = None,
    rule: str | None = None,
    samples: int | None = None,
    grid: Sequence[int] | None = None,
    arrows: Sequence[int] | None = None,
    length: str | None = None,
    tip: float | None = None,
    width: float | None = None,
    lines: Sequence[int] | None = None,
    dt: float | None = None,
    steps: int | None = None,
    box: Sequence[float] | None = None,
    colormap: Sequence[float] | None = None,
    number: str | None = None,
    outputs: dict | None = None,
    edge: Sequence[float] | None = None,
    style: dict | None = None,
    lsystem: dict | None = None,
    ifs: dict | None = None,
    fractal: dict | None = None,
    label: str = "",
):
    """Make `mobject` live: one of `at` (a point), `y` (a graph), `xy` (a parametric curve),
    `area`, `riemann`, `implicit` (F(x, y) = 0), `field` or `stream` (u, v), `z` (a surface
    z = f(x, y)), `xyz` (a surface in u, v) or `number` (a DecimalNumber's value, reading the
    sliders and `outputs`), drawn on `axes` (None: scene units, for a field, streamlines or a
    parametric surface); `style` its colours, opacities and stroke width (styles.py), or
    alone, a mobject's style. Returns `mobject`."""
    others = {
        k: v
        for k, v in {
            "at": at,
            "xy": xy,
            "area": area,
            "riemann": riemann,
            "implicit": implicit,
            "field": field,
            "stream": stream,
            "z": z,
            "xyz": xyz,
            "number": number,
            "lsystem": lsystem,
            "ifs": ifs,
            "fractal": fractal,
        }.items()
        if v is not None
    }
    # y= is a graph's expression, or the y range of a kind that has one
    y_range, y = (y, None) if others else (None, y)
    given = {**({"y": y} if y is not None else {}), **others}
    if not given and style is not None:
        given = {"style": None}
    if len(given) != 1:
        raise ValueError(
            "a live object is one of at=, y=, xy=, area=, riemann=, implicit=, field=, "
            "stream=, z=, xyz=, number=, lsystem=, ifs= or fractal=, or style= alone"
        )
    key, expr = next(iter(given.items()))
    kind = {
        "at": "point",
        "y": "graph",
        "xy": "curve",
        "z": "surface",
        "xyz": "surface_uv",
    }.get(key, key)
    name = f"live {kind}{f' {label!r}' if label else ''} ({caller()})"
    extra = {
        "x": x, "y": y_range, "t": t, "u": u, "v": v, "n": n, "rule": rule,
        "samples": samples, "grid": grid, "arrows": arrows, "length": length, "tip": tip,
        "width": width, "lines": lines, "dt": dt, "steps": steps, "box": box,
        "colormap": colormap, "outputs": outputs, "edge": edge,
    }  # fmt: skip
    try:
        if axes is None and kind not in (
            "field",
            "stream",
            "surface_uv",
            "number",
            "style",
            "fractal",
            *cmv.DESIGNS,
        ):
            raise ValueError("it needs its axes=")
        entry = declare(kind, expr, extra, mobject)
        if style is not None:
            sliders = [s["entry"]["name"] for s in SLIDERS]
            entry["style"] = styles.declare_style(style, kind, sliders, parse)
    except ValueError as e:
        raise ValueError(f"{name}: {e}") from None
    if not isinstance(label, str) or len(label) > 200:
        raise ValueError(f"{name}: a label is a string of at most 200 characters")
    members = [m for m in mobject.get_family() if m.has_points()]
    if (
        kind not in ("riemann", "field", "stream", "implicit", "number", "lsystem")
        and len(members) != 1
    ):
        raise ValueError(
            f"{name}: a live {kind} is one mobject with points, not a group"
        )
    if kind in cmv.SURFACES:
        paint(mobject, entry, name)
    if kind == "fractal":
        from manimgx import ImageMobject

        if not isinstance(members[0], ImageMobject):
            raise ValueError(f"{name}: a live fractal is one ImageMobject")
    if kind == "ifs":
        from manimgx import PMobject

        fill = np.asarray(members[0].paint.fill)
        if not isinstance(members[0], PMobject) or (
            len(fill) and np.ptp(fill, 0).max() > 0
        ):
            raise ValueError(f"{name}: a live ifs is one PMobject of one colour")
    if len(LIVES) >= cmv.LIVE["live"]:
        raise ValueError(f"a film has at most {cmv.LIVE['live']} live objects")
    oid = mobject.__dict__.get(TAG)
    if oid is None:
        oid = add({"label": label, "move": False, "rotate": False, "scale": False})
        tag(mobject, oid)
    if any(e["entry"]["object"] == oid for e in LIVES):
        raise ValueError(f"{name}: its object is live already")
    # the header's order: object, part, kind, map, then the kind's own fields
    mapped = {} if kind in cmv.UNMAPPED else {"map": None}
    entry = {"object": oid, "part": 0, "kind": kind, **mapped, **entry}
    own = (*cmv.VARIABLES[kind], *cmv.ELEMENTS.get(kind, ()), *cmv.CONSTANTS)
    if kind == "field":
        own += ("r",)  # its length reads r
    if entry.get("kernel") == "iterate":
        own += cmv.COMPLEX_NAMES
    own += tuple(entry.get("from", {}))
    uses = {s for s in names_in(entry) if s not in own}
    for ref in entry.get(
        "from", {}
    ).values():  # a number reads its sources' sliders too
        uses |= set(
            next(o["uses"] for o in LIVES if o["entry"]["object"] == ref["object"])
        )
    uses = sorted(uses)
    LIVES.append(
        {
            "mob": mobject,
            "axes": axes,
            "entry": entry,
            "uses": uses,
            "name": name,
            "done": False,
        }
    )
    return mobject


def declare(kind, expr, extra: dict, mobject) -> dict:
    """The kind's own fields of a live object's entry."""
    sliders = [s["entry"]["name"] for s in SLIDERS]
    own = [*cmv.VARIABLES[kind], *sliders]
    allowed = {
        "point": (),
        "graph": ("x", "samples"),
        "curve": ("t", "samples"),
        "area": ("x", "samples"),
        "riemann": ("x", "n", "rule"),
        "implicit": ("x", "y", "grid"),
        "field": ("x", "y", "arrows", "length", "tip", "width"),
        "stream": ("x", "y", "lines", "dt", "steps", "box"),
        "surface": ("x", "y", "grid", "colormap"),
        "surface_uv": ("u", "v", "grid", "colormap"),
        "number": ("outputs", "edge"),
        "style": (),
        "lsystem": (),
        "ifs": (),
        "fractal": (),
    }[kind]
    if wrong := [k for k, v in extra.items() if v is not None and k not in allowed]:
        raise ValueError(f"a {kind} doesn't take {', '.join(wrong)}")

    def trees(n: int, names) -> list:
        if not (
            isinstance(expr, Sequence) and not isinstance(expr, str) and len(expr) == n
        ):
            raise ValueError(f"its expression is {n} expressions")
        return [parse(e, names) for e in expr]

    def span(key: str) -> list:
        r = extra[key]
        if r is None:
            raise ValueError(f"a {kind} needs its {key}=(lo, hi)")
        lo, hi = (number(v) for v in r)
        if not lo < hi:
            raise ValueError(f"{key}=(lo, hi), lo < hi")
        return [lo, hi]

    def pair(key: str, lo: int, hi: int, default=None) -> list:
        g = extra[key] if extra[key] is not None else default
        if g is None:
            raise ValueError(f"a {kind} needs its {key}=(nx, ny)")
        if not cmv._grid([*g], lo, hi):
            raise ValueError(f"{key}= is two whole numbers, {lo} to {hi}")
        return [int(n) for n in g]

    if kind == "point":
        return {"at": trees(2, sliders)}
    if kind in cmv.DESIGNS:
        return designs.declare(kind, expr, sliders, parse)
    if kind == "fractal":
        ranges = {
            s["entry"]["name"]: (s["entry"]["min"], s["entry"]["max"]) for s in SLIDERS
        }
        return designs.declare_fractal(expr, sliders, parse, ranges)
    if kind == "style":
        return {}
    if kind == "number":
        refs = {}
        for out_name, (source, out) in (extra["outputs"] or {}).items():
            oid = source.__dict__.get(TAG)
            entry = next(
                (o["entry"] for o in LIVES if o["entry"]["object"] == oid), None
            )
            if entry is None:
                raise ValueError(
                    f"outputs={out_name!r} names a mobject that isn't live (declare it first)"
                )
            if out not in cmv.OUTPUTS.get(entry["kind"], ()):
                raise ValueError(f"a live {entry['kind']} has no output {out!r}")
            refs[out_name] = {"object": oid, "part": entry["part"], "output": out}
        if len(refs) > cmv.LIVE["from"]:
            raise ValueError(f"a number reads at most {cmv.LIVE['from']} outputs")
        e = styles.declare_number(
            mobject, expr, extra["edge"], [*sliders, *refs], parse
        )
        return {**({"from": refs} if refs else {}), **e}
    if kind in cmv.RUNG4:
        return declare_rung4(
            kind, expr, extra, mobject, own, sliders, span, pair, trees
        )
    key = "t" if kind == "curve" else "x"
    lo, hi = span(key)
    if kind == "riemann":
        n, rule = extra["n"], extra["rule"]
        if n is None:
            raise ValueError(
                "a riemann needs n=, its rectangles (an expression of sliders)"
            )
        rule = "left" if rule is None else rule
        if rule not in cmv.RULES:
            raise ValueError(f"rule= is one of {', '.join(cmv.RULES)}")
        return {
            "x": [lo, hi],
            "n": parse(n, sliders),
            "rule": rule,
            "y": parse(expr, own),
        }
    samples = SAMPLES[kind] if extra["samples"] is None else extra["samples"]
    if not cmv._samples(samples):
        raise ValueError("samples= is 2 to 10000")
    if kind == "curve":
        return {"t": [lo, hi], "samples": samples, "xy": trees(2, own)}
    return {"x": [lo, hi], "samples": samples, "y": parse(expr, own)}


def declare_rung4(kind, expr, extra, mobject, own, sliders, span, pair, trees) -> dict:
    """An implicit curve's, field's, streamlines' or surface's own fields."""
    cap = cmv.LIVE
    if kind == "implicit":
        x, y = span("x"), span("y")
        g = pair("grid", 2, cap["implicit_cells"], IMPLICIT_GRID)
        if g[0] * g[1] > cap["implicit_grid"]:
            raise ValueError(f"grid= has at most {cap['implicit_grid']} cells")
        return {"x": x, "y": y, "grid": g, "f": parse(expr, own)}
    if kind == "field":
        x, y = span("x"), span("y")
        arrow = next(
            (m for m in mobject.get_family() if hasattr(m, "tip_length")), None
        )
        tip = (
            extra["tip"]
            if extra["tip"] is not None
            else getattr(arrow, "tip_length", TIP)
        )
        width = extra["width"]
        if width is None:
            width = getattr(arrow, "initial_stroke_width", WIDTH * 100) / 100
        for k, value in (("tip", tip), ("width", width)):
            if not (cmv._number(value) and 0 < value <= cap["arrow_size"]):
                raise ValueError(f"{k}= is above 0, at most {cap['arrow_size']}")
        return {
            "x": x,
            "y": y,
            "arrows": pair("arrows", 1, cap["arrows"]),
            "uv": trees(2, own),
            "length": parse(extra["length"] or LENGTH, ["r", *sliders]),
            "tip": number(tip),
            "width": number(width),
        }
    if kind == "stream":
        x, y = span("x"), span("y")
        g = pair("lines", 1, cap["lines"])
        if g[0] * g[1] > cap["lines"]:
            raise ValueError(f"lines= start at most {cap['lines']} lines")
        dt = number(extra["dt"] if extra["dt"] is not None else DT)
        # as StreamLines steps: its virtual_time over dt, and one more
        virtual = getattr(mobject, "virtual_time", VIRTUAL_TIME)
        steps = (
            extra["steps"]
            if extra["steps"] is not None
            else int(np.ceil(virtual / dt)) + 1
        )
        if not dt > 0:
            raise ValueError("dt= is above 0")
        if not cmv._integer(steps, 1, cap["steps"]):
            raise ValueError(f"steps= is 1 to {cap['steps']}")
        b = extra["box"]
        if b is None or len(b) != 4:
            raise ValueError(
                "a stream needs its box=(x0, x1, y0, y1), where its lines stop"
            )
        b = [number(v) for v in b]
        if not (b[0] < b[1] and b[2] < b[3]):
            raise ValueError("box=(x0, x1, y0, y1), x0 < x1, y0 < y1")
        return {
            "x": x,
            "y": y,
            "lines": g,
            "uv": trees(2, own),
            "dt": dt,
            "steps": int(steps),
            "box": b,
        }
    a, b = ("u", "v") if kind == "surface_uv" else ("x", "y")
    ra, rb = span(a), span(b)
    resolution = getattr(mobject, "resolution", None)
    if isinstance(resolution, int):
        resolution = (resolution, resolution)
    g = pair("grid", 1, cap["surface_cells"], resolution)
    entry = {a: ra, b: rb, "grid": g}
    if extra["colormap"] is not None:
        lo, hi = (number(c) for c in extra["colormap"])
        if not lo < hi:
            raise ValueError("colormap=(lo, hi), lo < hi")
        entry["colormap"] = [lo, hi]
    if kind == "surface":
        entry["z"] = parse(expr, own)
    else:
        entry["xyz"] = trees(3, own)
    return entry


def paint(mob, entry: dict, name: str) -> None:
    """A live surface's paint is one colour or set_fill_by_value's colormap (as colormap=
    says): Capy keeps the record's paint and gives its own vertices only."""
    p = mob.paint
    if getattr(p, "colormap", False):
        if "colormap" not in entry:
            raise ValueError(
                f"{name}: it is coloured by value: pass its colorscale's (lo, hi) as colormap="
            )
    elif "colormap" in entry:
        raise ValueError(
            f"{name}: colormap= is for a surface coloured by set_fill_by_value"
        )
    elif len(np.asarray(p.fill)) > 1:
        raise ValueError(
            f"{name}: a live surface is one colour or coloured by value, not per face "
            "(a checkerboard): pass checkerboard_colors=False or set_fill_by_value"
        )


def names_in(entry: dict) -> set[str]:
    """The names an entry's trees use."""
    if entry.get("kind") == "fractal":
        return _names(cmv.fractal_trees(entry))
    trees = [*entry.get("at", []), *entry.get("xy", []), *entry.get("uv", [])]
    trees += [*entry.get("xyz", [])]
    trees += [entry[k] for k in ("y", "n", "f", "length", "z", "value") if k in entry]
    trees += [entry[k] for k in ("depth", "angle", "step", "heading") if k in entry]
    trees += [*entry.get("start", []), *entry.get("weights", [])]
    trees += [t for m in entry.get("maps", []) for t in m]
    for key, v in entry.get("style", {}).items():
        trees += (
            [v["t"]] if isinstance(v, dict) else v if key in ("fill", "stroke") else [v]
        )

    return _names(trees)


def _names(trees: list) -> set[str]:
    """The names `trees` use."""

    def walk(node) -> set[str]:
        if isinstance(node, str):
            return {node}
        if isinstance(node, list):
            return set().union(*map(walk, node[1:]))
        return set()

    return set().union(*map(walk, trees))


# ── at a section's end ──────────────────────────────────────────────────────────────────────
def settle(update, records: dict[int, int], at: float) -> None:
    """At the end of a section whose last frame is at `at` seconds: take the sliders' values
    and the live objects' maps, and check the live objects against the scene. `update` runs the
    scene's updaters; `records` is how many records each tagged object drew in that frame."""
    sliders = [s for s in SLIDERS if not s["done"]]
    for s in sliders:
        e, value = s["entry"], float(s["tracker"].get_value())
        if not e["min"] <= value <= e["max"]:
            raise ValueError(
                f"slider {e['name']!r}: its value where the film stops ({value:g}) is outside "
                f"[{e['min']}, {e['max']}]"
            )
        e["value"], s["at"], s["done"] = number(value), at, True
    mine = {s["entry"]["name"]: s for s in sliders}
    for obj in [o for o in LIVES if not o["done"]]:
        name, entry = obj["name"], obj["entry"]
        if other := [u for u in obj["uses"] if u not in mine]:
            raise ValueError(f"{name}: it uses slider {other[0]!r} of another section")
        drawn = records.get(entry["object"], 0)
        if entry["kind"] == "field":
            entry["part"] = first_tip(obj["mob"], name)
        if drawn <= entry["part"]:
            raise ValueError(f"{name}: it isn't drawn where its section ends")
        obj["default"] = styles.default_style(entry, obj["mob"])
        if drawn > 1 and entry["kind"] not in ("point", "style"):
            # its other records, which the live path replaces (a Riemann group's other
            # rectangles, and the transparent copies `become` leaves it); a point is posed
            # whole, so it keeps them
            if drawn - 1 > cmv.LIVE["hide"]:
                raise ValueError(
                    f"{name}: it draws more than {cmv.LIVE['hide'] + 1} records"
                )
            hide = [p for p in range(drawn) if p != entry["part"]]
            keys = list(entry)
            at = keys.index("part") + 1
            entry = obj["entry"] = {
                **{k: entry[k] for k in keys[:at]},
                "hide": hide,
                **{k: entry[k] for k in keys[at:]},
            }
        if entry["kind"] in cmv.UNMAPPED:  # in scene units, no map
            from manimgx import config

            size = max(config.frame_width, config.frame_height)
            if entry["kind"] == "number":
                num = [
                    m
                    for m in obj["mob"].get_family()
                    if hasattr(m, "num_decimal_places")
                ][-1]
                point = num.get_critical_point([*entry["edge"], 0])
                entry["anchor"] = [number(round(float(v), 6)) for v in point[:2]]
            if entry["kind"] == "fractal":
                entry["box"] = [
                    number(round(v, 6)) for v in designs.image_box(obj["mob"])
                ]
        elif obj["axes"] is None:  # a field, streamlines or a surface in scene units
            from manimgx import config

            three = entry["kind"] in cmv.SURFACES
            entry["map"] = (
                [1, 0, 0, 0, 0, 1, 0, 0, 0, 0, 1, 0] if three else [1, 0, 0, 0, 1, 0]
            )
            size = max(config.frame_width, config.frame_height)
        elif entry["kind"] in cmv.SURFACES:
            entry["map"], size = affine3(obj["axes"], name)
        else:
            entry["map"], size = affine(obj["axes"], name)
        check(obj, [mine[u] for u in obj["uses"]], update, size)
        obj["done"] = True


def affine(axes, name: str) -> tuple[list[float], float]:
    """The axes' map [ax, bx, cx, ay, by, cy] from `c2p`, and their size; ValueError if they are
    not linear and flat."""
    o, ux, uy = (np.asarray(axes.c2p(*p), float) for p in ((0, 0), (1, 0), (0, 1)))
    a = np.array([ux - o, uy - o, o])  # rows: x's, y's and the origin's place
    probe = [(2.5, -1.5), (-3.25, 2.75), (7.0, 5.0)]
    for px, py in probe:
        want = px * a[0] + py * a[1] + a[2]
        got = np.asarray(axes.c2p(px, py), float)
        if not np.allclose(got, want, rtol=1e-6, atol=1e-6):
            raise ValueError(
                f"{name}: its axes are not linear (log axes can't be live)"
            )
    if not np.isfinite(a).all() or np.abs(a[:, 2]).max() > 1e-6:
        raise ValueError(f"{name}: its axes are not flat in the scene's plane (z = 0)")
    m = [a[0, 0], a[1, 0], a[2, 0], a[0, 1], a[1, 1], a[2, 1]]
    return [number(round(float(v), 8)) for v in m], max(axes.width, axes.height)


def affine3(axes, name: str) -> tuple[list[float], float]:
    """3D axes' map [ax, bx, cx, dx, ay, …, dz] from `c2p`, and their size; ValueError if they are
    not linear."""
    o = np.asarray(axes.c2p(0, 0, 0), float)
    cols = [
        np.asarray(axes.c2p(*p), float) - o for p in ((1, 0, 0), (0, 1, 0), (0, 0, 1))
    ]
    a = np.column_stack([*cols, o])  # 3 × 4
    for p in [(2.5, -1.5, 0.75), (-3.25, 2.75, -1.5), (7.0, 5.0, 3.0)]:
        if not np.allclose(axes.c2p(*p), a @ [*p, 1], rtol=1e-6, atol=1e-6):
            raise ValueError(
                f"{name}: its axes are not linear (log axes can't be live)"
            )
    if not np.isfinite(a).all():
        raise ValueError(f"{name}: its axes have no finite map")
    size = max(axes.width, axes.height, getattr(axes, "depth", 0))
    return [number(round(float(v), 8)) for v in a.ravel()], size


def first_tip(mob, name: str) -> int:
    """A field's first arrow tip among its records (members with points, in order): its
    filled outline is the paint Capy draws every arrow in."""
    from manimgx.mobjects.shapes import ArrowTip

    members = [m for m in mob.get_family() if m.has_points()]
    tip = next((i for i, m in enumerate(members) if isinstance(m, ArrowTip)), None)
    if tip is None:
        raise ValueError(
            f"{name}: a live field is an ArrowVectorField, its arrows tipped"
        )
    return tip


def to_scene(m, x, y) -> np.ndarray:
    return np.stack([m[0] * x + m[1] * y + m[2], m[3] * x + m[4] * y + m[5]], -1)


def check(obj, sliders: list[dict], update, size: float) -> None:
    """The mobject against its expression at 5 values of each slider it uses; the trackers are
    put back (and the updaters run) after."""
    tol = obj["tolerance"] = TOLERANCE * size
    env = {s["entry"]["name"]: float(s["tracker"].get_value()) for s in SLIDERS}
    trials = (
        [(None, None)]
        if not sliders
        else [
            (s, v)
            for s in sliders
            for v in np.linspace(s["entry"]["min"], s["entry"]["max"], VALUES)
        ]
    )
    try:
        for s, value in trials:
            if s is not None:
                s["tracker"].set_value(value)
                update()
                env = dict(env, **{s["entry"]["name"]: float(value)})
            at = f" at {s['entry']['name']} = {value:g}" if s else ""
            if obj["entry"]["kind"] == "number":
                if wrong := styles.number_off(obj, env, evaluate, sources(obj)):
                    raise ValueError(f"{obj['name']}: {wrong}{at}")
            elif obj["entry"]["kind"] != "style":
                off = disagreement(obj, env)
                if off > tol:
                    raise ValueError(
                        f"{obj['name']}: the scene draws it {off:.3g} from its expression{at} "
                        f"(more than {tol:.3g}, 1% of its axes' size)"
                    )
            if wrong := style_off(obj, env):
                if not obj.get("default"):
                    raise ValueError(f"{obj['name']}: {wrong}{at}")
                # the scene's colours aren't the gradient it was given: one paint, as before
                drop_default(obj)
                print(
                    f"{obj['name']}: its colours aren't one gradient ({wrong}{at}); Capy draws "
                    "it in its first record's paint (pass style= to colour it)",
                    file=sys.stderr,
                )
    finally:
        for s in sliders:
            s["tracker"].set_value(s["entry"]["value"])
        if sliders:
            update()


def drop_default(obj) -> None:
    """Take back the fill `default_style` gave a live object."""
    e = obj["entry"]
    del e["style"]["fill"]
    if not e["style"]:
        del e["style"]
    obj["default"] = False


def sources(obj) -> dict:
    """A number's outputs by name: (the source's entry, its output)."""
    return {
        name: (
            next(o["entry"] for o in LIVES if o["entry"]["object"] == ref["object"]),
            ref["output"],
        )
        for name, ref in obj["entry"].get("from", {}).items()
    }


def style_off(obj, env) -> str | None:
    """How the scene's paint disagrees with the live object's style here, if it does: its
    part's for what reads no element variable, each Riemann rectangle's or arrow's for what
    does (its i, n, x, y and r as Capy reads them)."""
    e = obj["entry"]
    style = e.get("style")
    if not style:
        return None
    members = [m for m in obj["mob"].get_family() if m.has_points()]
    each = styles.per_element(style, e["kind"])
    if (part := e["part"]) < len(members):
        uniform = [k for k in style if k not in each]
        if uniform and (
            wrong := styles.style_off(
                style, styles.paint_of(members[part]), env, evaluate, uniform
            )
        ):
            return wrong
    if not each:
        return None
    for k, (paint, values) in enumerate(elements(obj, env)):
        if wrong := styles.style_off(style, paint, dict(env, **values), evaluate, each):
            return f"its element {k}'s {wrong.removeprefix('its ')}"
    return None


def elements(obj, env) -> list:
    """A Riemann sum's rectangles or a field's arrows drawn, each its paint (a rectangle's, an
    arrow tip's) and its element variables as Capy has them."""
    e, mob = obj["entry"], obj["mob"]
    if e["kind"] == "riemann":
        rects = shown(mob)
        n = float(evaluate(e["n"], env))
        if not np.isfinite(n):
            return []
        count = int(np.clip(np.floor(n), 1, 1000))
        lo, hi = e["x"]
        w = (hi - lo) / count
        out = []
        for i, rect in enumerate(rects[:count]):
            x = lo + (i + {"left": 0, "mid": 0.5, "right": 1}[e["rule"]]) * w
            y = float(evaluate(e["y"], dict(env, x=x)))
            out.append((styles.paint_of(rect), {"i": i, "n": count, "x": x, "y": y}))
        return out
    from manimgx.mobjects.shapes import Arrow, ArrowTip

    m = e["map"]
    arrows = [a for a in mob.get_family() if isinstance(a, Arrow)]
    starts = [
        (x, y)
        for x in grid_points(*e["x"], e["arrows"][0])
        for y in grid_points(*e["y"], e["arrows"][1])
    ]
    drawn = []
    for (x, y), arrow in zip(starts, arrows):
        u, v = (float(evaluate(t, dict(env, x=x, y=y))) for t in e["uv"])
        r = float(np.hypot(m[0] * u + m[1] * v, m[3] * u + m[4] * v))
        length = float(evaluate(e["length"], dict(env, r=r)))
        if r > 0 and np.isfinite(r + length) and length > 0:
            tip = next((t for t in arrow.get_family() if isinstance(t, ArrowTip)), None)
            if tip is not None:
                drawn.append((styles.paint_of(tip), {"x": x, "y": y, "r": r}))
    return [(p, dict(vals, i=i, n=len(drawn))) for i, (p, vals) in enumerate(drawn)]


def shown(mob) -> list:
    """The members of `mob` that draw something."""
    return [
        m
        for m in mob.get_family()
        if m.has_points()
        and (
            getattr(m, "get_fill_opacity", lambda: 1)() > 0
            or getattr(m, "get_stroke_opacity", lambda: 1)() > 0
        )
    ]


def disagreement(obj, env) -> float:
    """How far (scene units) the mobject is from its expression at these slider values."""
    e, mob = obj["entry"], obj["mob"]
    if e["kind"] == "fractal":
        return fractal_off(obj, env)
    m, kind = e["map"], e["kind"]
    if kind in cmv.DESIGNS:
        return design_off(obj, env)
    if kind in cmv.RUNG4:
        return {
            "implicit": implicit_off,
            "field": field_off,
            "stream": stream_off,
            "surface": surface_off,
            "surface_uv": surface_off,
        }[kind](obj, env)
    if kind == "point":
        p = to_scene(m, *(evaluate(t, env) for t in e["at"]))
        if not np.isfinite(p).all():
            return np.inf
        return float(np.linalg.norm(np.asarray(mob.get_center())[:2] - p))
    if kind in ("graph", "curve"):
        span = e["t"] if kind == "curve" else e["x"]
        s = np.linspace(*span, e["samples"])
        var = "t" if kind == "curve" else "x"
        env = dict(env, **{var: s})
        x, y = (
            (evaluate(t, env) for t in e["xy"])
            if kind == "curve"
            else (s, evaluate(e["y"], env))
        )
        x, y = np.broadcast_to(x, s.shape), np.broadcast_to(y, s.shape)
        mine = runs(as_capy(to_scene(m, x, y), kind == "graph"))
        theirs = polylines(shown(mob))
        if not mine or not theirs:
            return np.inf
        # what shows: each side's points in the frame against the other's whole path, so
        # a graph's legs off the frame (toward an asymptote) don't count
        return max(
            farthest(in_frame(np.concatenate(mine)), theirs),
            farthest(in_frame(np.concatenate(theirs)), mine),
        )
    members = shown(mob)
    if not members:
        return np.inf
    pts = np.concatenate([np.asarray(x.points)[:, :2] for x in members])
    box = np.r_[pts.min(0), pts.max(0)]
    lo, hi = e["x"]
    if kind == "area":
        s = np.linspace(lo, hi, e["samples"])
        y = np.broadcast_to(evaluate(e["y"], dict(env, x=s)), s.shape)
        ok = np.isfinite(y)
        xs, ys = np.r_[lo, s[ok], hi], np.r_[0, y[ok], 0]
    else:
        n = float(evaluate(e["n"], env))
        if not np.isfinite(n):
            return 0.0  # no value: Capy keeps what it drew last, so there is nothing to check
        count = int(np.clip(np.floor(n), 1, 1000))
        if count != len(members):
            return np.inf
        dx = (hi - lo) / count
        left = lo + dx * np.arange(count)
        at = left + {"left": 0, "right": dx, "mid": dx / 2}[e["rule"]]
        h = np.nan_to_num(
            np.broadcast_to(evaluate(e["y"], dict(env, x=at)), at.shape), nan=0
        )
        xs = np.r_[left, left + dx, left, left + dx]
        ys = np.r_[np.zeros(2 * count), h, h]
    q = to_scene(m, xs, ys)
    return float(np.abs(np.r_[q.min(0), q.max(0)] - box).max())


# Capy's rules for a live path's samples (films/live.ts): past FAR scene units a sample has no
# value, and a graph that leaps more than LEAP between samples breaks there (an asymptote).
FAR = 100.0
LEAP = 8.0


def as_capy(p: np.ndarray, graph: bool) -> np.ndarray:
    """Scene samples as Capy draws them: none past FAR; a graph broken where it leaps."""
    p = np.array(p, float)
    p[~(np.abs(p) <= FAR).all(1)] = np.nan
    if graph:
        for i in range(1, len(p)):
            dy = p[i, 1] - p[i - 1, 1]
            if abs(dy) > LEAP:
                p[i if abs(p[i, 1]) > abs(p[i - 1, 1]) else i - 1] = np.nan
    return p


def in_frame(p: np.ndarray) -> np.ndarray:
    """The points inside the scene's frame; one at least (the nearest), so a check has
    something to measure."""
    from manimgx import config

    w, h = config.frame_width / 2, config.frame_height / 2
    inside = (np.abs(p[:, 0]) <= w) & (np.abs(p[:, 1]) <= h)
    return p[inside] if inside.any() else p


def runs(p: np.ndarray) -> list[np.ndarray]:
    """A sampled path's runs of finite points (two or more each)."""
    ok = np.isfinite(p).all(1)
    edges = np.flatnonzero(np.diff(np.r_[0, ok.astype(int), 0]))
    return [p[a:b] for a, b in zip(edges[::2], edges[1::2]) if b - a >= 2]


def polylines(members, per: int = 8) -> list[np.ndarray]:
    """Members' cubic paths sampled as polylines, one per subpath."""
    t = np.linspace(0, 1, per + 1)
    w = np.stack(
        [(1 - t) ** 3, 3 * (1 - t) ** 2 * t, 3 * (1 - t) * t**2, t**3]
    )  # Bernstein
    out = []
    for mob in members:
        for sub in mob.get_subpaths():
            c = np.asarray(sub, float)[:, :2].reshape(
                -1, 4, 2
            )  # cubics' control points
            if len(c):
                out.append(np.einsum("kt,nkd->ntd", w, c).reshape(-1, 2))
    return out


def farthest(points: np.ndarray, lines: list[np.ndarray]) -> float:
    """The largest distance from any of `points` to the nearest segment of `lines`."""
    a = np.concatenate([seg[:-1] for seg in lines])
    b = np.concatenate([seg[1:] for seg in lines])
    d, ab = np.full(len(points), np.inf), b - a
    len2 = np.maximum((ab**2).sum(1), 1e-18)
    for i in range(0, len(points), 256):
        p = points[i : i + 256, None, :]
        u = np.clip(((p - a) * ab).sum(2) / len2, 0, 1)
        d[i : i + 256] = np.sqrt((((a + u[..., None] * ab) - p) ** 2).sum(2)).min(1)
    return float(d.max())


def nearest(points: np.ndarray, cloud: np.ndarray) -> float:
    """The largest distance from any of `points` to the nearest of `cloud`."""
    d = np.full(len(points), np.inf)
    for i in range(0, len(points), 256):
        p = points[i : i + 256, None, :]
        d[i : i + 256] = np.sqrt(((cloud[None] - p) ** 2).sum(2)).min(1)
    return float(d.max()) if len(d) else 0.0


def both_ways(mine: list[np.ndarray], theirs: list[np.ndarray]) -> float:
    """Polylines against polylines, each side's points in the frame against the other side."""
    if not mine and not theirs:
        return 0.0  # neither draws anything
    if not mine or not theirs:
        return np.inf
    return max(
        farthest(in_frame(np.concatenate(mine)), theirs),
        farthest(in_frame(np.concatenate(theirs)), mine),
    )


def implicit_off(obj, env) -> float:
    """The curve the scene draws against F = 0's crossings of Capy's grid edges (the edges a
    pole crosses left out, as Capy's tracing does)."""
    e, m = obj["entry"], obj["entry"]["map"]
    (x0, x1), (y0, y1), (nx, ny) = e["x"], e["y"], e["grid"]
    X, Y = np.meshgrid(
        np.linspace(x0, x1, nx + 1), np.linspace(y0, y1, ny + 1), indexing="ij"
    )
    F = np.broadcast_to(evaluate(e["f"], dict(env, x=X, y=Y)), X.shape)
    found = []
    for a, b, ax, ay, bx, by in (
        (F[:-1], F[1:], X[:-1], Y[:-1], X[1:], Y[1:]),
        (F[:, :-1], F[:, 1:], X[:, :-1], Y[:, :-1], X[:, 1:], Y[:, 1:]),
    ):
        with np.errstate(all="ignore"):
            cross = np.isfinite(a) & np.isfinite(b) & ((a < 0) != (b < 0))
            t = a[cross] / (a[cross] - b[cross])
            px, py = (
                ax[cross] + t * (bx[cross] - ax[cross]),
                ay[cross] + t * (by[cross] - ay[cross]),
            )
            at = np.broadcast_to(evaluate(e["f"], dict(env, x=px, y=py)), px.shape)
            keep = np.abs(at) <= np.maximum(np.abs(a[cross]), np.abs(b[cross])) / 4
        found.append(np.stack([px[keep], py[keep]], 1))
    p = as_capy(to_scene(m, *np.concatenate(found).T), False)
    mine = p[np.isfinite(p).all(1)]
    theirs = polylines(shown(obj["mob"]))
    if not len(mine) and not theirs:
        return 0.0
    if not len(mine) or not theirs:
        return np.inf
    return max(
        farthest(in_frame(mine), theirs),
        nearest(in_frame(np.concatenate(theirs)), mine),
    )


def grid_points(lo: float, hi: float, n: int) -> np.ndarray:
    """A field's n start points over [lo, hi], both ends (n = 1: lo)."""
    return np.linspace(lo, hi, n) if n > 1 else np.array([lo])


def field_off(obj, env) -> float:
    """The scene's arrows' tails and points against the expression's (Capy's arrows)."""
    from manimgx.mobjects.shapes import Arrow

    e, m = obj["entry"], obj["entry"]["map"]
    X, Y = np.meshgrid(
        grid_points(*e["x"], e["arrows"][0]),
        grid_points(*e["y"], e["arrows"][1]),
        indexing="ij",
    )
    X, Y = X.ravel(), Y.ravel()
    U, V = (np.broadcast_to(evaluate(t, dict(env, x=X, y=Y)), X.shape) for t in e["uv"])
    wx, wy = m[0] * U + m[1] * V, m[3] * U + m[4] * V
    r = np.hypot(wx, wy)
    length = np.broadcast_to(evaluate(e["length"], dict(env, r=r)), r.shape)
    ok = np.isfinite(r + length) & (r > 0) & (length > 0)
    tail = to_scene(m, X, Y)
    with np.errstate(all="ignore"):
        head = tail + np.stack([wx, wy], 1) / r[:, None] * length[:, None]
    mine = np.concatenate([tail[ok], head[ok]])
    mine = mine[(np.abs(mine) <= FAR).all(1)]
    arrows = [a for a in obj["mob"].get_family() if isinstance(a, Arrow)]
    theirs = np.array(
        [[*a.get_start()[:2]] for a in arrows] + [[*a.get_end()[:2]] for a in arrows]
    ).reshape(-1, 2)
    if not len(mine) and not len(theirs):
        return 0.0
    if not len(mine) or not len(theirs):
        return np.inf
    return max(nearest(in_frame(mine), theirs), nearest(in_frame(theirs), mine))


def stream_off(obj, env) -> float:
    """Each of the scene's lines against the expression's Euler line from the same start (both
    in the starts' order, x then y), what shows of each against the other."""
    e, m = obj["entry"], obj["entry"]["map"]
    x0, x1, y0, y1 = e["box"]
    theirs = [line for line in obj["mob"].get_family()[1:] if line.has_points()]
    starts = [
        (sx, sy)
        for sx in grid_points(*e["x"], e["lines"][0])
        for sy in grid_points(*e["y"], e["lines"][1])
    ]
    if len(theirs) != len(starts):
        return np.inf
    worst = 0.0
    for (sx, sy), line in zip(starts, theirs):
        p, points = np.array([sx, sy]), []
        for _ in range(e["steps"] + 1):
            if not (x0 <= p[0] <= x1 and y0 <= p[1] <= y1):
                break
            points.append(p)
            u, v = (float(evaluate(t, dict(env, x=p[0], y=p[1]))) for t in e["uv"])
            p = p + e["dt"] * np.array([u, v])
        mine = runs(as_capy(to_scene(m, *np.array(points).T), False)) if points else []
        worst = max(worst, both_ways(mine, polylines([line])))
    return worst


def surface_off(obj, env) -> float:
    """The scene's surface samples against the expression (z = f(x, y): its height above
    each sample; in u, v: at the Surface's own grid), and both meshes' boxes; with a colormap,
    its colours' places along it."""
    e, mob, name = obj["entry"], obj["mob"], obj["name"]
    M = np.array(e["map"], float).reshape(3, 4)
    P = np.asarray(mob.points, float)[:, :3]
    if not len(P):
        return np.inf
    math = np.linalg.solve(M[:, :3], (P - M[:, 3]).T).T
    if e["kind"] == "surface":
        (x0, x1), (y0, y1) = e["x"], e["y"]
        z = np.broadcast_to(
            evaluate(e["z"], dict(env, x=math[:, 0], y=math[:, 1])), len(P)
        )
        eps = 1e-6 * (1 + max(abs(x0), abs(x1), abs(y0), abs(y1)))
        inside = (math[:, 0] >= x0 - eps) & (math[:, 0] <= x1 + eps)
        inside &= (math[:, 1] >= y0 - eps) & (math[:, 1] <= y1 + eps) & np.isfinite(z)
        off = np.abs(math[inside, 2] - z[inside]) * np.linalg.norm(M[:, 2])
        worst = float(off.max()) if inside.any() else np.inf
    else:
        res = getattr(mob, "resolution", None)
        if res is None:
            raise ValueError(f"{name}: a live surface_uv is a Surface")
        nu, nv = (res, res) if isinstance(res, int) else res
        U, V = np.meshgrid(
            np.linspace(*mob.u_range[:2], nu + 1),
            np.linspace(*mob.v_range[:2], nv + 1),
            indexing="ij",
        )
        xyz = [
            np.broadcast_to(evaluate(t, dict(env, u=U.ravel(), v=V.ravel())), U.size)
            for t in e["xyz"]
        ]
        mine = (M @ np.vstack([*xyz, np.ones(U.size)])).T
        if mine.shape != P.shape:
            return np.inf
        ok = np.isfinite(mine).all(1)
        worst = (
            float(np.linalg.norm(mine[ok] - P[ok], axis=1).max())
            if ok.any()
            else np.inf
        )
    # the boxes: the expression's grid, as Capy draws it, against the scene's samples
    (a0, a1), (b0, b1) = (
        (e["u"], e["v"]) if e["kind"] == "surface_uv" else (e["x"], e["y"])
    )
    nx, ny = e["grid"]
    A, B = np.meshgrid(
        np.linspace(a0, a1, nx + 1), np.linspace(b0, b1, ny + 1), indexing="ij"
    )
    A, B = A.ravel(), B.ravel()
    if e["kind"] == "surface":
        xyz = [A, B, np.broadcast_to(evaluate(e["z"], dict(env, x=A, y=B)), A.shape)]
    else:
        xyz = [
            np.broadcast_to(evaluate(t, dict(env, u=A, v=B)), A.shape) for t in e["xyz"]
        ]
    grid = (M @ np.vstack([*xyz, np.ones(A.size)])).T
    grid = grid[np.isfinite(grid).all(1) & (np.abs(grid) <= FAR).all(1)]
    if not len(grid):
        return np.inf
    box = np.abs(np.r_[grid.min(0), grid.max(0)] - np.r_[P.min(0), P.max(0)]).max()
    if "colormap" in e:
        lo, hi = e["colormap"]
        want = (0.5 + 255 * np.clip((math[:, 2] - lo) / (hi - lo), 0, 1)) / 256
        uvs = getattr(mob, "uvs", None)
        if uvs is None or np.abs(np.asarray(uvs)[:, 0] - want).max() > 2 / 256:
            raise ValueError(
                f"{name}: its colours are not set_fill_by_value's of z over colormap=({lo:g}, {hi:g})"
            )
    return max(worst, float(box))


def design_off(obj, env) -> float:
    """An L-system's lines against the scene's, both ways (what shows); an IFS's points against
    the scene's cloud: the tolerance if fewer than CLOUD_SHARE of either are near the other."""
    e, mob = obj["entry"], obj["mob"]
    if e["kind"] == "lsystem":
        lines = designs.lines_at(e, env, evaluate)
        if lines is None:
            return 0.0  # no value: Capy keeps what it drew last
        mine = [r for p in lines for r in runs(as_capy(p, False))]
        return both_ways(mine, polylines(shown(mob)))
    tol = obj["tolerance"]
    mine = designs.cloud_at(e, env, evaluate)
    theirs = np.asarray(mob.points, float)[:, :2]
    worst = min(
        designs.near_share(mine, theirs, tol), designs.near_share(theirs, mine, tol)
    )
    return 0.0 if worst >= designs.CLOUD_SHARE else np.inf


def fractal_off(obj, env) -> float:
    """The scene's image against the kernel's picture at its pixels (the tolerance past, unless
    PIXEL_SHARE of them are within PIXEL_OFF), and its box against the entry's."""
    e, mob = obj["entry"], obj["mob"]
    box = max(abs(a - b) for a, b in zip(designs.image_box(mob), e["box"]))
    theirs = np.asarray(mob.pixel_array)[:, :, :3].astype(np.int64)
    mine = designs.picture_at(e, env, evaluate, (theirs.shape[1], theirs.shape[0]))
    if mine is None:
        return box  # no value: Capy keeps what it drew last
    near = (np.abs(mine.astype(np.int64) - theirs) <= designs.PIXEL_OFF).all(2).mean()
    return box if near >= designs.PIXEL_SHARE else np.inf


def header(slides: list[list]) -> dict:
    """The header's "sliders" and "live" (none if the film has neither)."""
    if not SLIDERS and not LIVES:
        return {}
    sliders = []
    for s in SLIDERS:
        entry = dict(s["entry"])
        if slides and s.get("done"):
            section = next(
                (
                    i
                    for i, (start, end, _) in enumerate(slides)
                    if start <= s["at"] < end
                ),
                len(slides) - 1,
            )
            entry["section"] = section
        sliders.append(entry)
    return {"sliders": sliders, "live": [o["entry"] for o in LIVES]}
