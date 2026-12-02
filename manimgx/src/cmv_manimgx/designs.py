"""Designs (the format's addendum 3): an L-system drawn by a turtle and an IFS's point cloud,
drawn again by Capy as a slider moves; and fractals (addendum 4), a kernel's picture Capy draws
again on the GPU over the image's box (`Fractal`, `picture`, below).

    tree = always_redraw(lambda: LSystem("F", {"F": "F[+F]F[-F]F"}, angle=25 + 10 * a.get_value(),
                                         depth=3, step=0.5 ** 3, start=(0, -3)))
    live(tree, lsystem={"axiom": "F", "rules": {"F": "F[+F]F[-F]F"}, "angle": "25+10*a",
                        "depth": "3", "step": "0.5^d", "start": ("0", "-3")})

    fern = always_redraw(lambda: IFS(FERN_MAPS(a.get_value()), [1, 85, 7, 7], points=20000))
    live(fern, ifs={"maps": [...6 expressions each...], "weights": ["1", "85", "7", "7"],
                    "points": 20000})

An L-system's axiom and rules are strings of letters and the turtle's + - [ ] |: F and G draw a
step, f and g move one without drawing, + turns left by the angle (degrees), - right, | turns
round, [ and ] keep and take back the turtle's place and heading; other letters only grow.
Its `depth` (an expression of the sliders, floored, kept to 0-max_depth) says how often the
rules are applied; `angle`, `step`, `start` and `heading` may read the sliders and d, the depth
drawn. max_depth defaults to the deepest the sliders reach (each sampled at 9 values), and no
depth up to it may grow past 200,000 letters or 20,000 steps (counted, never expanded).

An IFS is up to 8 affine maps (x, y) -> (a x + b y + e, c x + d y + f), each six expressions of
the sliders, picked with their weights by the chaos game from (0, 0): `skip` iterations, then
`points` kept. Its random numbers are mulberry32's from `seed`, so Capy draws the very points
IFS() makes. The scene's cloud is one PMobject of one colour.

Both are in their axes' units (axes=), or the scene's without. The exporter checks the scene's
mobject at 5 values of each slider: an L-system's lines against the turtle's within 1% of the
axes' size both ways; an IFS's points against the chaos game's, 99% of each within 1% of the
other's.
"""

import builtins
import math
from collections.abc import Sequence

import numpy as np

from . import cmv

FAR = 100.0  # Capy's (films/live.ts): a point past it isn't drawn
DEPTH_SAMPLES = 9  # values of each slider the default max_depth is found at
CLOUD_SHARE = 0.99  # of an IFS's points within the tolerance of the other cloud's
MASK = 0xFFFFFFFF


def expand(axiom: str, rules: dict, depth: int) -> str:
    """The L-system's string after `depth` rewrites."""
    s = axiom
    for _ in range(depth):
        s = "".join(rules.get(c, c) for c in s)
    return s


def turtle(
    word: str, angle: float, step: float, start: Sequence[float], heading: float
) -> list[np.ndarray]:
    """The polylines the turtle draws for `word`, in the design's units: one per run of steps
    drawn without a move or a ] between them."""
    x, y, th = float(start[0]), float(start[1]), float(heading)
    stack, lines, line = [], [], None
    for c in word:
        if c in "FGfg":
            r = th * math.pi / 180
            nx, ny = x + step * math.cos(r), y + step * math.sin(r)
            if c in "FG":
                if line is None:
                    line = [(x, y)]
                    lines.append(line)
                line.append((nx, ny))
            else:
                line = None
            x, y = nx, ny
        elif c == "+":
            th += angle
        elif c == "-":
            th -= angle
        elif c == "|":
            th += 180
        elif c == "[":
            stack.append((x, y, th))
        elif c == "]":
            x, y, th = stack.pop()
            line = None
    return [np.array(p, float) for p in lines]


def mulberry32(seed: int):
    """mulberry32's numbers in [0, 1) from `seed`, as JavaScript computes them (Capy's)."""
    a = seed & MASK

    def imul(p: int, q: int) -> int:
        return (p * q) & MASK

    def next_value() -> float:
        nonlocal a
        a = (a + 0x6D2B79F5) & MASK
        t = imul(a ^ (a >> 15), a | 1)
        t = ((t + imul(t ^ (t >> 7), t | 61)) & MASK) ^ t
        return ((t ^ (t >> 14)) & MASK) / 2**32

    return next_value


def chaos(
    maps: Sequence[Sequence[float]],
    weights: Sequence[float],
    points: int,
    skip: int,
    seed: int,
) -> np.ndarray:
    """The chaos game's points (n × 2, the design's units): from (0, 0), each iteration applies
    a map picked by weight; the first `skip` are dropped. Empty if no weight is above 0."""
    # whole numbers may come as floats (3.0), as JavaScript and Go read them
    points, skip, seed = int(points), int(skip), int(seed)
    w = [v if math.isfinite(v) and v > 0 else 0.0 for v in map(float, weights)]
    total = sum(w)
    if not total > 0:
        return np.zeros((0, 2))
    cum, s = [], 0.0
    for v in w:
        s += v
        cum.append(s / total)
    last = max(k for k, v in enumerate(w) if v > 0)
    rand = mulberry32(seed)
    x = y = 0.0
    out = np.empty((points, 2))
    for i in range(skip + points):
        u = rand()
        k = next((j for j, c in enumerate(cum) if u < c), last)
        a, b, c, d, e, f = maps[k]
        x, y = a * x + b * y + e, c * x + d * y + f
        if i >= skip:
            out[i - skip] = (x, y)
    return out


def LSystem(
    axiom: str,
    rules: dict,
    angle: float,
    depth: int,
    step: float,
    start: Sequence[float] = (0, 0),
    heading: float = 90,
    axes=None,
    **kwargs,
):
    """A VMobject of the lines the L-system's turtle draws (as Capy draws them), on `axes`
    (None: in scene units); kwargs are the VMobject's style."""
    from manimgx import VMobject

    lines = turtle(expand(axiom, rules, int(depth)), angle, step, start, heading)
    cubics = []
    for p in lines:
        q = (
            np.array([axes.c2p(x, y) for x, y in p])
            if axes
            else np.c_[p, np.zeros(len(p))]
        )
        a, b = q[:-1], q[1:]
        cubics.append(
            np.stack([a, a + (b - a) / 3, a + 2 * (b - a) / 3, b], 1).reshape(-1, 3)
        )
    vm = VMobject(**kwargs)
    if cubics:
        vm.set_points(np.concatenate(cubics))
    return vm


def IFS(
    maps: Sequence[Sequence[float]],
    weights: Sequence[float],
    points: int = 20000,
    skip: int = 20,
    seed: int = 1,
    axes=None,
    **kwargs,
):
    """A PMobject of the chaos game's points (as Capy draws them), on `axes` (None: in scene
    units); kwargs are the cloud's style (`color`, `stroke_width` its points' size)."""
    from manimgx import PMobject

    p = chaos(maps, weights, points, skip, seed)
    q = np.array([axes.c2p(x, y) for x, y in p]) if axes else np.c_[p, np.zeros(len(p))]
    cloud = PMobject(**kwargs)
    if len(q):
        cloud.add_points(q)
    return cloud


def declare(kind: str, spec, sliders: list[str], parse) -> dict:
    """An L-system's or IFS's own header fields from its spec (a dict of expressions)."""
    if not isinstance(spec, dict):
        raise ValueError(f"{kind}= is a dict")
    cap = cmv.LIVE
    if kind == "ifs":
        known = {"maps", "weights", "points", "skip", "seed"}
        if wrong := sorted(set(spec) - known):
            raise ValueError(f"an ifs doesn't take {', '.join(wrong)}")
        maps = spec.get("maps")
        if not (isinstance(maps, Sequence) and 1 <= len(maps) <= cap["maps"]):
            raise ValueError(f"an ifs has 1 to {cap['maps']} maps")
        trees = []
        for m in maps:
            if not (isinstance(m, Sequence) and not isinstance(m, str) and len(m) == 6):
                raise ValueError("an ifs map is six expressions (a, b, c, d, e, f)")
            trees.append([parse(v, sliders) for v in m])
        weights = spec.get("weights", ["1"] * len(maps))
        if len(weights) != len(maps):
            raise ValueError("an ifs has one weight per map")
        entry = {
            "maps": trees,
            "weights": [parse(v, sliders) for v in weights],
            "points": spec.get("points", 20000),
            "skip": spec.get("skip", 20),
            "seed": spec.get("seed", 1),
        }
        for key, hi in (
            ("points", cap["ifs_points"]),
            ("skip", cap["ifs_skip"]),
            ("seed", MASK),
        ):
            lo = 1 if key == "points" else 0
            if not cmv._integer(entry[key], lo, hi):
                raise ValueError(f"an ifs's {key}= is a whole number, {lo} to {hi}")
        return entry
    known = {
        "axiom",
        "rules",
        "angle",
        "depth",
        "max_depth",
        "step",
        "start",
        "heading",
    }
    if wrong := sorted(set(spec) - known):
        raise ValueError(f"an lsystem doesn't take {', '.join(wrong)}")
    for key in ("axiom", "rules", "angle", "depth", "step"):
        if key not in spec:
            raise ValueError(f"an lsystem needs its {key}")
    own = ["d", *sliders]
    start = spec.get("start", ("0", "0"))
    if not (
        isinstance(start, Sequence) and not isinstance(start, str) and len(start) == 2
    ):
        raise ValueError("an lsystem's start is two expressions (x, y)")
    entry = {
        "axiom": spec["axiom"],
        "rules": dict(spec["rules"]),
        "depth": parse(spec["depth"], sliders),
        "max_depth": spec.get("max_depth"),
        "angle": parse(spec["angle"], own),
        "step": parse(spec["step"], own),
        "start": [parse(v, own) for v in start],
        "heading": parse(spec.get("heading", "90"), own),
    }
    if entry["max_depth"] is None:
        entry["max_depth"] = deepest(entry["depth"], sliders)
    try:
        cmv.check_design(entry, "lsystem", sliders, "it")
    except cmv.Invalid as e:
        raise ValueError(str(e).removeprefix("it ").removeprefix("it's ")) from None
    return entry


def deepest(depth, sliders: list[str]) -> int:
    """The deepest depth the tree gives over its sliders' ranges (each at DEPTH_SAMPLES values,
    every combination), floored, kept to 0-max_depth."""
    from .live import SLIDERS, evaluate, names_in

    used = [s["entry"] for s in SLIDERS if s["entry"]["name"] in names_in({"n": depth})]
    grids = np.meshgrid(*(np.linspace(s["min"], s["max"], DEPTH_SAMPLES) for s in used))
    env = {s["name"]: g.ravel() for s, g in zip(used, grids)}
    d = np.asarray(evaluate(depth, env), float)
    d = d[np.isfinite(d)]
    top = int(np.floor(d.max())) if len(d) else 0
    return min(max(top, 0), cmv.LIVE["max_depth"])


def lines_at(e: dict, env: dict, evaluate) -> list[np.ndarray] | None:
    """An L-system's polylines in scene units, as Capy draws them, at these slider values;
    None where its depth has no value (Capy keeps what it drew)."""
    d = float(evaluate(e["depth"], env))
    if not math.isfinite(d):
        return None
    d = min(max(math.floor(d), 0), int(e["max_depth"]))
    own = dict(env, d=d)
    angle, step, heading = (
        float(evaluate(e[k], own)) for k in ("angle", "step", "heading")
    )
    start = [float(evaluate(t, own)) for t in e["start"]]
    if not all(map(math.isfinite, (angle, step, heading, *start))):
        return []
    m = e["map"]
    out = []
    for p in turtle(expand(e["axiom"], e["rules"], d), angle, step, start, heading):
        out.append(np.stack([m[0] * p[:, 0] + m[1] * p[:, 1] + m[2],
                             m[3] * p[:, 0] + m[4] * p[:, 1] + m[5]], 1))  # fmt: skip
    return out


def cloud_at(e: dict, env: dict, evaluate) -> np.ndarray:
    """An IFS's points in scene units, as Capy draws them, at these slider values."""
    maps = [[float(evaluate(t, env)) for t in m] for m in e["maps"]]
    weights = [float(evaluate(t, env)) for t in e["weights"]]
    p = chaos(maps, weights, e["points"], e["skip"], e["seed"])
    m = e["map"]
    with np.errstate(all="ignore"):
        q = np.stack([m[0] * p[:, 0] + m[1] * p[:, 1] + m[2],
                      m[3] * p[:, 0] + m[4] * p[:, 1] + m[5]], 1)  # fmt: skip
    return q[np.isfinite(q).all(1) & (np.abs(q) <= FAR).all(1)]


def near_share(points: np.ndarray, cloud: np.ndarray, tol: float) -> float:
    """The share of `points` with a point of `cloud` within `tol` (a grid of tol-wide cells)."""
    if not len(points):
        return 1.0
    if not len(cloud):
        return 0.0
    cells: dict[tuple[int, int], list] = {}
    for p, key in zip(cloud, map(tuple, np.floor(cloud / tol).astype(np.int64))):
        cells.setdefault(key, []).append(p)
    cells = {k: np.array(v) for k, v in cells.items()}
    near = 0
    for p, (i, j) in zip(points, np.floor(points / tol).astype(np.int64)):
        for di in (-1, 0, 1):
            for dj in (-1, 0, 1):
                c = cells.get((i + di, j + dj))
                if c is not None and (((c - p) ** 2).sum(1) <= tol * tol).any():
                    near += 1
                    break
            else:
                continue
            break
    return near / len(points)


# ── fractals (addendums 4 and 5) ────────────────────────────────────────────────────────────
PIXEL_SHARE = 0.99  # of a fractal's pixels within PIXEL_OFF of the kernel's
PIXEL_OFF = 2  # of 255, each channel


def _mix(colors: np.ndarray, s: np.ndarray, cyclic: bool) -> np.ndarray:
    """The colours (k, 3) mixed at s in [0, k) (cyclic: the last's next is the first) or
    [0, k - 1]."""
    k = len(colors)
    i = np.minimum(np.floor(s).astype(np.int64), k - 1 if cyclic else k - 2)
    f = (s - i)[..., None]
    nxt = (i + 1) % k if cyclic else i + 1
    return colors[i] * (1 - f) + colors[nxt] * f


def picture(
    kernel: str,
    window: Sequence[float],
    pixels: Sequence[int],
    *,
    colors,
    inside,
    iterations: int = 0,
    power: int = 2,
    cycle: float = 32,
    c: Sequence[float] = (0, 0),
    coefficients: Sequence[Sequence[float]] = (),
    f=None,
    range: Sequence[float] = (0, 1),
    z0=None,
    step=None,
    stop: dict | None = None,
    degree: int | None = None,
) -> np.ndarray:
    """The kernel's picture, (h, w, 3) uint8, as Capy draws it (in float64): `f` is a
    field's function of x and y arrays; an iterate's `z0` and `c` are functions of p (the
    pixels' points, complex) or numbers, its `step` a function of z, c, w and p (each the
    pixels still iterating)."""
    w, h = int(pixels[0]), int(pixels[1])
    re0, re1, im0, im1 = map(float, window)
    x = re0 + (np.arange(w) + 0.5) * (re1 - re0) / w
    y = im1 - (np.arange(h) + 0.5) * (im1 - im0) / h
    p = x[None, :] + 1j * y[:, None]
    colors, inside = np.asarray(colors, float), np.asarray(inside, float)
    out = np.empty((h, w, 3))
    out[:] = inside
    with np.errstate(all="ignore"):
        if kernel == "iterate":
            _iterate(out, p, z0, c, step, stop, degree, iterations, cycle, colors)
        elif kernel == "field":
            v = np.broadcast_to(np.asarray(f(p.real, p.imag), float), p.shape)
            ok = np.isfinite(v)
            lo, hi = range
            t = np.clip((v[ok] - lo) / (hi - lo), 0, 1)
            out[ok] = _mix(colors, t * (len(colors) - 1), False)
        elif kernel == "newton":
            z, left = p.copy(), np.ones(p.shape, bool)
            done = np.zeros(p.shape, bool)
            a = [complex(re, im) for re, im in coefficients]
            for _ in builtins.range(iterations):
                if not left.any():
                    break
                q, dq = np.full(z.shape, a[0]), np.zeros(z.shape, complex)
                for ak in a[1:]:
                    dq, q = dq * z + q, q * z + ak
                stop = left & (dq == 0)
                left &= ~stop
                s = np.where(left, q / np.where(dq == 0, 1, dq), 0)
                z = np.where(left, z - s, z)
                hit = left & (np.abs(s) ** 2 < 1e-10)
                done |= hit
                left &= ~hit
            t = np.angle(z[done]) / (2 * np.pi)
            out[done] = _mix(colors, (t - np.floor(t)) * len(colors), True)
        else:
            julia = kernel == "julia"
            z = p.copy() if julia else np.zeros(p.shape, complex)
            cc = complex(*c) if julia else p
            left = np.ones(p.shape, bool)
            nu = np.zeros(p.shape)
            for n in builtins.range(iterations):
                r2 = z.real**2 + z.imag**2
                out_now = left & (r2 > 256)
                nu[out_now] = (
                    n
                    + 1
                    - np.log(0.5 * np.log(r2[out_now]) / np.log(16)) / np.log(power)
                )
                left &= ~out_now
                if not left.any():
                    break
                z = np.where(left, z**power + cc, z)
            esc = ~left
            t = nu[esc] / cycle
            out[esc] = _mix(colors, (t - np.floor(t)) * len(colors), True)
    return np.round(np.clip(out, 0, 1) * 255).astype(np.uint8)


def _iterate(out, p, z0, c, step, stop, degree, iterations, cycle, colors) -> None:
    """An iterate kernel's colours into `out`, as Capy's shader: z = z0(p), c = c(p), w = 0,
    then w <- z and z <- step until z escapes (tested first; a z that isn't finite counts as
    escaped, coloured by its count) or converges (a z that isn't finite stays inside)."""
    at = lambda v: np.broadcast_to(
        np.asarray(v(p) if callable(v) else v, complex), p.shape
    )
    z, cc = at(z0).copy(), at(c).copy()
    w = np.zeros(p.shape, complex)
    left, done = np.ones(p.shape, bool), np.zeros(p.shape, bool)
    t = np.zeros(p.shape)
    escape = "escape" in stop
    if escape:
        r2_out = float(stop["escape"]) ** 2
        log_r = math.log(stop["escape"])
    for n in builtins.range(iterations):
        if escape:
            r2 = z.real**2 + z.imag**2
            bad = left & ~_finite32(r2)
            hit = left & ~bad & (r2 > r2_out)
            t[bad] = n
            t[hit] = (
                n
                if degree is None
                else (n + 1 - np.log(0.5 * np.log(r2[hit]) / log_r) / math.log(degree))
            )
            left &= ~(bad | hit)
            done |= bad | hit
        if not left.any():
            break
        # a step that reads none of z, c, w, p is one number: every pixel's
        nxt = np.broadcast_to(
            np.asarray(step(z[left], cc[left], w[left], p[left]), complex),
            z[left].shape,
        )
        if not escape:
            s = nxt - z[left]
        w[left], z[left] = z[left], nxt
        if not escape:
            d = s.real**2 + s.imag**2
            zz = nxt.real**2 + nxt.imag**2
            stuck = ~_finite32(d) | ~_finite32(zz)
            hit = ~stuck & (d < stop["converge"])
            idx = np.flatnonzero(left)
            t.flat[idx[hit]] = (
                np.angle(nxt[hit]) / (2 * np.pi)
                if stop["color"] == "angle"
                else n / cycle
            )
            done.flat[idx[hit]] = True
            left.flat[idx[stuck | hit]] = False
    if escape:
        t = t / cycle
    out[done] = _mix(colors, (t[done] - np.floor(t[done])) * len(colors), True)


F32_MAX = 3.4028234663852886e38


def _finite32(v):
    """Finite where Capy's shader, in f32, still has a number: a |z|² past f32's largest is
    infinite there."""
    return np.isfinite(v) & (np.abs(v) <= F32_MAX)


def cpow(a, n: int):
    """a^n for a whole n by squaring and multiplying, as Capy's shader does."""
    r, b = np.ones_like(a), a
    while True:
        if n & 1:
            r = r * b
        n >>= 1
        if not n:
            return r
        b = b * b


def complex_value(tree, env: dict):
    """A checked complex tree's value (arrays broadcast): its names' values in `env` (z, c,
    w, p complex; the sliders real), i, pi and e."""
    if isinstance(tree, str):
        return {"i": 1j, "pi": math.pi, "e": math.e}.get(tree, env.get(tree))
    if not isinstance(tree, list):
        return complex(tree)
    op, args = tree[0], tree[1:]
    if op == "^":
        n = args[1]
        return cpow(
            complex_value(args[0], env), round(env[n]) if isinstance(n, str) else int(n)
        )
    v = [complex_value(a, env) for a in args]
    match op:
        case "+":
            return sum(v[1:], v[0])
        case "*":
            out = v[0]
            for a in v[1:]:
                out = out * a
            return out
        case "-":
            return v[0] - v[1]
        case "/":
            return v[0] / v[1]
        case "neg":
            return -v[0]
        case "re":
            return np.real(v[0]) + 0j
        case "im":
            return np.imag(v[0]) + 0j
        case "conj":
            return np.conj(v[0])
        case "abs":
            return np.abs(v[0]) + 0j
    return {
        "exp": np.exp,
        "sin": np.sin,
        "cos": np.cos,
        "sinh": np.sinh,
        "cosh": np.cosh,
    }[op](v[0])


def Fractal(
    kernel: str,
    window: Sequence[float],
    box: Sequence[float],
    pixels: Sequence[int] = (480, 270),
    **kernel_args,
):
    """An ImageMobject of the kernel's picture (`picture`) filling `box` [x0, x1, y0, y1] in
    scene units."""
    from manimgx import ImageMobject

    x0, x1, y0, y1 = map(float, box)
    img = ImageMobject(
        picture(kernel, window, pixels, **kernel_args), scale_to_resolution=0
    )
    img.stretch_to_fit_width(x1 - x0).stretch_to_fit_height(y1 - y0)
    return img.move_to(np.array([(x0 + x1) / 2, (y0 + y1) / 2, 0]))


def declare_fractal(spec, sliders: list[str], parse, ranges: dict) -> dict:
    """A fractal's own header fields from its spec (expressions and numbers; an iterate's z0,
    c and step complex expressions, its degree a number or a slider's name); its box is the
    scene image's, taken where its section ends. `ranges` holds each slider's (min, max)."""
    if not isinstance(spec, dict):
        raise ValueError("fractal= is a dict")
    kernel = spec.get("kernel")
    own = {
        "mandelbrot": {"iterations", "power", "cycle"},
        "julia": {"iterations", "power", "cycle", "c"},
        "newton": {"iterations", "coefficients"},
        "field": {"f", "range"},
        "iterate": {"iterations", "cycle", "z0", "c", "step", "stop", "degree"},
    }.get(kernel)
    if own is None:
        raise ValueError(f"a fractal's kernel is one of {', '.join(cmv.KERNELS)}")
    if wrong := sorted(set(spec) - own - {"kernel", "window", "colors", "inside"}):
        raise ValueError(f"a {kernel} fractal doesn't take {', '.join(wrong)}")
    needs = {"c", "coefficients", "f", "range", "z0", "step", "stop"} & own
    for key in ("window", "colors", "inside", *sorted(needs)):
        if key not in spec:
            raise ValueError(f"a {kernel} fractal needs its {key}")
    entry = {
        "kernel": kernel,
        "box": None,
        "window": [parse(v, sliders) for v in spec["window"]],
    }
    if "iterations" in own:
        entry["iterations"] = spec.get("iterations", 300)
    if "power" in own:
        entry["power"], entry["cycle"] = spec.get("power", 2), spec.get("cycle", 32)
    if kernel == "iterate":
        plane = ["p", "i", *sliders]
        complex_ = lambda v, names: parse(
            v, names, cmv.COMPLEX_FUNCTIONS, cmv.LIVE["complex_nodes"]
        )
        entry["z0"], entry["c"] = (
            complex_(spec["z0"], plane),
            complex_(spec["c"], plane),
        )
        entry["step"] = complex_(spec["step"], ["z", "c", "w", *plane])
        entry["stop"], entry["cycle"] = dict(spec["stop"]), spec.get("cycle", 32)
        if "degree" in spec:
            entry["degree"] = spec["degree"]
    if kernel == "julia":
        entry["c"] = [parse(v, sliders) for v in spec["c"]]
    if kernel == "newton":
        entry["coefficients"] = [
            [parse(v, sliders) for v in c] for c in spec["coefficients"]
        ]
    if kernel == "field":
        entry["f"] = parse(spec["f"], ["x", "y", *sliders])
        entry["range"] = [float(v) for v in spec["range"]]
    entry["colors"] = [[float(v) for v in c] for c in spec["colors"]]
    entry["inside"] = [float(v) for v in spec["inside"]]
    try:
        cmv.check_fractal({**entry, "box": [-1, 1, -1, 1]}, sliders, "it", ranges)
    except cmv.Invalid as e:
        raise ValueError(str(e).removeprefix("it ").removeprefix("it's ")) from None
    return entry


def image_box(mob) -> list[float]:
    """An ImageMobject's box [x0, x1, y0, y1] in scene units."""
    p = np.asarray(mob.points, float)
    return [
        float(p[:, 0].min()),
        float(p[:, 0].max()),
        float(p[:, 1].min()),
        float(p[:, 1].max()),
    ]


def picture_at(
    e: dict, env: dict, evaluate, pixels: Sequence[int]
) -> np.ndarray | None:
    """A fractal's picture at these slider values, at `pixels`; None where its window or
    kernel numbers have no value (Capy keeps what it drew)."""
    num = lambda t: float(evaluate(t, env))
    window = [num(t) for t in e["window"]]
    args = {"colors": e["colors"], "inside": e["inside"]}
    for key in ("iterations", "power", "cycle", "range"):
        if key in e:
            args[key] = e[key]
    if e["kernel"] == "julia":
        args["c"] = [num(t) for t in e["c"]]
    if e["kernel"] == "newton":
        args["coefficients"] = [[num(t) for t in c] for c in e["coefficients"]]
    if e["kernel"] == "field":
        args["f"] = lambda x, y: evaluate(e["f"], dict(env, x=x, y=y))
    if not all(map(math.isfinite, [*window, *args.get("c", ()),
                                   *(v for c in args.get("coefficients", ()) for v in c)])):  # fmt: skip
        return None
    if e["kernel"] == "iterate":
        args["z0"] = lambda p: complex_value(e["z0"], dict(env, p=p))
        args["c"] = lambda p: complex_value(e["c"], dict(env, p=p))
        args["step"] = lambda z, c, w, p: complex_value(
            e["step"], dict(env, z=z, c=c, w=w, p=p)
        )
        args["stop"] = e["stop"]
        d = e.get("degree")
        args["degree"] = round(env[d]) if isinstance(d, str) else d
    return picture(e["kernel"], window, pixels, **args)
