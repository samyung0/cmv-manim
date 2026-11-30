"""Live styles and numbers (the format's addendum 2): a live object's colours, opacities and
stroke width from its sliders, and a DecimalNumber Capy writes again from a value.

    live(bars, axes=axes, riemann="f(x)", x=(0, 3), n="m", style={
        "fill": gradient((BLUE, YELLOW), "i/max(n-1, 1)"), "fill_opacity": "a/2"})
    live(dot, axes=axes, at=("1", "a"), style={"fill": ("a/3", "0.2", "1-a/3")})
    live(circle, style={"stroke_width": "4*a"})               a part's style alone
    live(value, number="b")                                   a DecimalNumber showing b
    live(total, number="s", outputs={"s": (area, "area")})    showing an area's size

A style's colours are three expressions (red, green, blue in 0-1) or a gradient: evenly spaced
colours and a position t in 0-1, mixed in OKLab as ManimGX's color_gradient mixes them (or in
sRGB, as its fields colour by length). A Riemann sum's style may read each rectangle's i (from
0), n, x (its sample) and y (its value there); a field's each arrow's i, n, x, y (its start)
and r (its vector's length). Opacities are 0-1; the stroke width is ManimGX's (hundredths of a
scene unit) and reads only the sliders.

A Riemann sum whose rectangles' colours run between two (color=(A, B)) and a field coloured by
its vectors' lengths get that style unless given one. The exporter checks every style against
the scene at the same slider values it checks the shapes at.

A number is a DecimalNumber (no unit, ellipsis or background rectangle) tagged as one live
object: the exporter stores its characters' outlines at the size the scene shows it (0-9, the
minus, and the point, comma and plus it may need), the gap between them, and where the scene
keeps it (the point of its box at its edge_to_fix, or edge=). Capy lays the digits out as
DecimalNumber does and draws them in the number's first record, hiding the rest. Its value is an
expression of the sliders and of `outputs`: another live object's output by name, (mobject,
"area") an area's signed size, (mobject, "sum") a Riemann sum's, (mobject, "x" or "y") a point's
coordinates, all in the axes' units.
"""

import numpy as np

from . import cmv

TOLERANCE = 0.01  # a colour's or opacity's parts (0-1), a stroke width's share
NUMBER_TOLERANCE = 0.01  # of a glyph's height, a number's characters' places


def number(v) -> int | float:
    """A finite number for the header, a whole one as an int (live.number's)."""
    v = float(v)
    if not np.isfinite(v):
        raise ValueError(f"{v} is not a finite number")
    return int(v) if v.is_integer() and abs(v) < 2**53 else v


def gradient(colors, t: str, mix: str = "oklab") -> dict:
    """A gradient for a style's fill or stroke: `colors` evenly spaced along it, the colour at
    `t` (an expression, clamped to 0-1), mixed in OKLab ("oklab", ManimGX's color_gradient)
    or sRGB ("srgb", its fields' colours by length)."""
    return {"stops": list(colors), "t": t, "mix": mix}


def rgb(color) -> list:
    """A colour as [r, g, b] in 0-1 (ManimGX's ManimColor reads it)."""
    from manimgx import ManimColor

    return [float(v) for v in ManimColor(color).to_rgb()]


def declare_style(style, kind: str, sliders: list, parse) -> dict:
    """A style's entry: its trees, parsed over the sliders and the kind's element variables."""
    if not isinstance(style, dict) or not style:
        raise ValueError(
            "style= is a dict of fill, fill_opacity, stroke, stroke_opacity or stroke_width"
        )
    if wrong := [k for k in style if k not in KEYS]:
        raise ValueError(f"a style has no {', '.join(wrong)}")
    own = [*cmv.ELEMENTS.get(kind, ()), *sliders]
    entry = {}
    for key in KEYS:
        if key not in style:
            continue
        v = style[key]
        if key in ("fill", "stroke"):
            entry[key] = color_entry(v, own, parse)
        else:
            entry[key] = parse(str(v), sliders if key == "stroke_width" else own)
    return entry


KEYS = ("fill", "fill_opacity", "stroke", "stroke_opacity", "stroke_width")


def color_entry(v, names, parse):
    """A colour's entry: a gradient, three expressions, or one colour (three numbers)."""
    if isinstance(v, dict):
        mix = v.get("mix", "oklab")
        if mix not in cmv.MIXES:
            raise ValueError(f"a gradient mixes in {' or '.join(cmv.MIXES)}")
        stops = [rgb(c) for c in v["stops"]]
        if not 2 <= len(stops) <= cmv.LIVE["stops"]:
            raise ValueError(f"a gradient has 2 to {cmv.LIVE['stops']} colours")
        return {
            "stops": [[number(round(c, 6)) for c in s] for s in stops],
            "t": parse(str(v["t"]), names),
            "mix": mix,
        }
    if (
        isinstance(v, (tuple, list))
        and len(v) == 3
        and all(isinstance(c, (str, int, float)) for c in v)
    ):
        return [parse(str(c), names) for c in v]
    return [number(round(c, 6)) for c in rgb(v)]


# ── evaluating a style as Capy does (films/live.ts) ─────────────────────────────────────
_LMS = np.array(
    [
        [0.4122214708, 0.5363325363, 0.0514459929],
        [0.2119034982, 0.6806995451, 0.1073969566],
        [0.0883024619, 0.2817188376, 0.6299787005],
    ]
)
_LAB = np.array(
    [
        [0.2104542553, 0.7936177850, -0.0040720468],
        [1.9779984951, -2.4285922050, 0.4505937099],
        [0.0259040371, 0.7827717662, -0.8086757660],
    ]
)


def _oklab(c: np.ndarray) -> np.ndarray:
    linear = np.where(c <= 0.04045, c / 12.92, ((c + 0.055) / 1.055) ** 2.4)
    return np.cbrt(linear @ _LMS.T) @ _LAB.T


def gradient_at(stops, mix: str, t: float) -> np.ndarray:
    """A gradient's colour at t, between the stops on either side."""
    stops = np.asarray(stops, float)
    p = min(1.0, max(0.0, t)) * (len(stops) - 1)
    k = min(int(np.floor(p)), len(stops) - 2)
    a = p - k
    lo, hi = stops[k], stops[k + 1]
    if a <= 0:
        return lo
    if a >= 1:
        return hi
    if mix == "srgb" or np.array_equal(lo, hi):
        return lo + (hi - lo) * a
    mixed = _oklab(lo) * (1 - a) + _oklab(hi) * a
    linear = np.clip((mixed @ np.linalg.inv(_LAB).T) ** 3 @ np.linalg.inv(_LMS).T, 0, 1)
    return np.where(
        linear <= 0.0031308, 12.92 * linear, 1.055 * linear ** (1 / 2.4) - 0.055
    )


def color_value(c, env, evaluate) -> np.ndarray:
    """A colour entry's [r, g, b] at these values (NaN: no value)."""
    if isinstance(c, dict):
        t = float(evaluate(c["t"], env))
        return (
            gradient_at(c["stops"], c["mix"], t)
            if np.isfinite(t)
            else np.full(3, np.nan)
        )
    v = np.array([float(evaluate(t, env)) for t in c])
    return np.where(np.isfinite(v), np.clip(v, 0, 1), np.nan)


def paint_of(m) -> dict:
    """A record's paint as the style compares it: fill and stroke RGBA, stroke width."""
    p = m.paint
    fill = np.asarray(p.fill, float).reshape(-1, 4)[0]
    stroke = np.asarray(p.stroke, float).reshape(-1, 4)[0]
    return {"fill": fill, "stroke": stroke, "stroke_width": float(m.get_stroke_width())}


def style_off(style: dict, paint: dict, env, evaluate, keys) -> str | None:
    """What of `paint` disagrees with the style's `keys` at these values, if anything."""
    for key in keys:
        if key not in style:
            continue
        v = style[key]
        if key in ("fill", "stroke"):
            want, got = color_value(v, env, evaluate), paint[key][:3]
        elif key == "stroke_width":
            want, got = (
                np.array([float(evaluate(v, env))]),
                np.array([paint["stroke_width"]]),
            )
            if np.all(np.abs(want - got) <= TOLERANCE * np.maximum(1, np.abs(got))):
                continue
            return f"its {key} is {got[0]:.3g}, its style's {want[0]:.3g}"
        else:
            want = np.array([float(evaluate(v, env))])
            want = np.clip(want, 0, 1)
            got = paint[key.split("_")[0]][3:4]
        if not np.all(np.isfinite(want)) or np.abs(want - got).max() > TOLERANCE:
            return f"its {key} is {np.round(got, 3).tolist()}, its style's {np.round(want, 3).tolist()}"
    return None


def per_element(style: dict, kind: str) -> set:
    """The style's keys that read an element variable."""
    own = set(cmv.ELEMENTS.get(kind, ()))

    def names(node) -> set:
        if isinstance(node, str):
            return {node}
        if isinstance(node, list) and node and isinstance(node[0], str):
            return set().union(*map(names, node[1:])) if len(node) > 1 else set()
        return set()

    out = set()
    for key, v in style.items():
        trees = (
            [v["t"]]
            if isinstance(v, dict)
            else v
            if isinstance(v, list) and key in ("fill", "stroke")
            else [v]
        )
        if any(names(t) & own for t in trees):
            out.add(key)
    return out


def default_style(entry: dict, mob) -> bool:
    """A Riemann sum's two-colour gradient, or a field's colours by length, unless the style
    sets its fill: the scene's own colours, as its colours change once the rectangles or
    arrows change. Whether it set one (the check drops it where the scene disagrees: a sum
    with show_signed_area's inverted rectangles keeps one paint, as before)."""
    style = entry.get("style", {})
    if "fill" in style or entry["kind"] not in ("riemann", "field"):
        return False
    if entry["kind"] == "field":
        if getattr(mob, "single_color", True):
            return False
        lo, hi = mob._color_range
        stops = [
            [number(round(float(c), 6)) for c in s] for s in np.asarray(mob.rgbs, float)
        ]
        t = ["/", ["-", "r", number(float(lo))], number(float(hi - lo))]
        fill = {"stops": stops, "t": t, "mix": "srgb"}
    else:
        members = [
            m for m in mob.get_family() if m.has_points() and paint_of(m)["fill"][3] > 0
        ]
        colours = [paint_of(m)["fill"][:3] for m in members]
        if len(colours) < 2 or all(np.allclose(c, colours[0]) for c in colours):
            return False
        stops = [
            [number(round(float(v), 6)) for v in c] for c in (colours[0], colours[-1])
        ]
        # color_gradient's: the k-th of n at k / (n - 1), one rectangle the last colour
        t = ["-", 1, ["/", ["-", ["-", "n", 1], "i"], ["max", ["-", "n", 1], 1]]]
        fill = {"stops": stops, "t": t, "mix": "oklab"}
    entry["style"] = {"fill": fill, **style}
    return True


# ── numbers ──────────────────────────────────────────────────────────────────────────────
def number_text(v: float, e: dict) -> str | None:
    """`v` as Capy writes it: Python's format with the number's places, sign and commas."""
    if not np.isfinite(v) or abs(v) >= 1e15:
        return None
    spec = f"{'+' if e['sign'] else ''}z{',' if e['commas'] else ''}.{e['digits']}f"
    text = format(float(v), spec)
    return text if len(text) <= 24 else None


def declare_number(mob, expr: str, edge, own: list, parse) -> dict:
    """A number's entry: its value, its places, and its characters' outlines at the size the
    scene shows it (every one it may need)."""
    from manimgx import DecimalNumber

    if not isinstance(mob, DecimalNumber):  # live() names the object in a ValueError
        raise ValueError("a live number is a DecimalNumber")  # noqa: TRY004
    if mob.unit is not None or mob.show_ellipsis or mob.include_background_rectangle:
        raise ValueError("a live number has no unit, ellipsis or background rectangle")
    if isinstance(mob.number, complex):
        raise ValueError("a live number is real")  # noqa: TRY004
    scale = mob.font_size / mob._font_size
    entry = {
        "value": parse(expr, own),
        "digits": int(mob.num_decimal_places),
        "sign": bool(mob.include_sign),
        "commas": bool(mob.group_with_commas),
        "gap": number(round(mob.digit_buff_per_font_unit * mob._font_size * scale, 8)),
        "anchor": None,  # where its section ends
        "edge": [
            int(np.sign(v))
            for v in (np.asarray(mob.edge_to_fix if edge is None else edge, float)[:2])
        ],
    }
    chars = (
        "0123456789-"
        + "." * (entry["digits"] > 0)
        + "," * entry["commas"]
        + "+" * entry["sign"]
    )
    entry["glyphs"] = {c: glyph(mob, c, scale) for c in chars}
    return entry


def glyph(mob, c: str, scale: float) -> dict:
    """Character `c` as the number typesets it, scaled as the scene shows it: its box, and its
    cubics from the box's lower left."""
    g = mob.mob_class(c).set(font_size=mob._font_size)
    g.scale(scale)
    lo, hi = np.asarray(g.boundary_box(), float)
    points, subpaths = [], []
    for m in g.get_family():
        if not m.has_points():
            continue
        for sub in m.get_subpaths():
            sub = np.asarray(sub, float)[:, :2] - lo[:2]
            first = len(points) // 8
            points += [number(round(float(v), 5)) for v in sub.ravel()]
            closed = int(np.allclose(sub[0], sub[-1], atol=1e-6))
            subpaths += [first, len(points) // 8, closed]
    if (
        len(points) // 8 > cmv.LIVE["glyph_cubics"]
        or len(subpaths) // 3 > cmv.LIVE["glyph_subpaths"]
    ):
        raise ValueError(f"its character {c!r} is too detailed to store (pending caps)")
    return {
        "box": [number(round(float(v), 6)) for v in (hi - lo)[:2]],
        "points": points,
        "subpaths": subpaths,
    }


def number_boxes(e: dict, text: str) -> np.ndarray:
    """Each character's box [x0, y0, x1, y1] where Capy lays `text` out (films/live.ts)."""
    gs = [e["glyphs"][c] for c in text]
    lefts, bottoms, x = [], [], 0.0
    for k, g in enumerate(gs):
        lefts.append(x)
        x += g["box"][0] + e["gap"]
        nxt = gs[k + 1] if k + 1 < len(gs) else None
        if text[k] == "-" and nxt:
            bottoms.append(nxt["box"][1] / 2 - g["box"][1])
        elif text[k] == ",":
            bottoms.append(-g["box"][1] / 2)
        else:
            bottoms.append(0.0)
    boxes = np.array(
        [
            [lx, by, lx + g["box"][0], by + g["box"][1]]
            for lx, by, g in zip(lefts, bottoms, gs)
        ]
    )
    lo, hi = boxes[:, :2].min(0), boxes[:, 2:].max(0)
    at = [
        lo[k] if d < 0 else hi[k] if d > 0 else (lo[k] + hi[k]) / 2
        for k, d in enumerate(e["edge"])
    ]
    shift = np.asarray(e["anchor"]) - at
    return boxes + np.r_[shift, shift]


def output(entry: dict, out: str, env, evaluate) -> float:
    """Another live object's output at these values, as Capy computes it."""
    if entry["kind"] == "point":
        return float(evaluate(entry["at"][0 if out == "x" else 1], env))
    lo, hi = entry["x"]
    if entry["kind"] == "area":
        xs = np.linspace(lo, hi, entry["samples"])
        ys = np.broadcast_to(evaluate(entry["y"], dict(env, x=xs)), xs.shape).astype(
            float
        )
        both = np.isfinite(ys[:-1]) & np.isfinite(ys[1:])
        return float(np.sum(((ys[:-1] + ys[1:]) / 2 * np.diff(xs))[both]))
    n = float(evaluate(entry["n"], env))
    if not np.isfinite(n):
        return float("nan")
    count = int(np.clip(np.floor(n), 1, 1000))
    w = (hi - lo) / count
    at = (
        lo + (np.arange(count) + {"left": 0, "mid": 0.5, "right": 1}[entry["rule"]]) * w
    )
    ys = np.broadcast_to(evaluate(entry["y"], dict(env, x=at)), at.shape).astype(float)
    return float(np.sum(np.where(np.isfinite(ys), ys, 0) * w))


def outline(m) -> np.ndarray:
    """A character's cubics' control points (x, y), in the order `glyph` stores them."""
    subs = [
        np.asarray(sub, float)[:, :2]
        for x in m.get_family()
        if x.has_points()
        for sub in x.get_subpaths()
    ]
    return np.concatenate(subs) if subs else np.zeros((0, 2))


def number_off(obj, env, evaluate, sources) -> str | None:
    """How the scene's number disagrees with its value here, if it does: each character's
    outline against its glyph where Capy lays the value out (or the value one in its last
    place either way, a rounding edge)."""
    e, mob = obj["entry"], obj["mob"]
    nums = [m for m in mob.get_family() if hasattr(m, "num_decimal_places")]
    if not nums:
        return "it is no DecimalNumber here"
    # what shows (`become` leaves a transparent copy of a character the last value had)
    chars = [
        c
        for c in nums[-1].submobjects
        if len(outline(c))
        and max(paint_of(x)["fill"][3] for x in c.get_family() if x.has_points()) > 0
    ]
    scope = dict(env)
    for name, (entry, out) in sources.items():
        scope[name] = output(entry, out, env, evaluate)
    value = float(evaluate(e["value"], scope))

    def off(text) -> float:
        if text is None or len(text) != len(chars):
            return np.inf
        worst = 0.0
        for c, box, ch in zip(text, number_boxes(e, text), chars):
            g = e["glyphs"][c]
            want = np.asarray(g["points"], float).reshape(-1, 2) + box[:2]
            got = outline(ch)
            if want.shape != got.shape:
                return np.inf
            worst = max(worst, np.abs(want - got).max() / max(1e-3, g["box"][1]))
        return worst

    mine = number_text(value, e)
    if off(mine) <= NUMBER_TOLERANCE:
        return None
    step = 10.0 ** -e["digits"]
    if any(off(number_text(value + d, e)) <= NUMBER_TOLERANCE for d in (-step, step)):
        return None  # a rounding edge: the same number but for its last place
    worst = off(mine)
    if np.isfinite(worst):
        return f"it isn't {mine} where Capy lays it out ({worst:.2g} of a character's height off)"
    return f"it doesn't show {mine} ({len(chars)} characters)"
