"""slider() and live(): the expression parser, the header's rules, and exports that check them."""

import json
import os
import subprocess
import sys
from pathlib import Path

import manimgx as m
import numpy as np
import pytest
from test_validate import drawn, video

from cmv_manimgx import cmv, live, slider
from cmv_manimgx.interactive import OBJECTS, STOPS
from cmv_manimgx.live import LIVES, SLIDERS, parse

SRC = Path(__file__).resolve().parents[1] / "src"


@pytest.fixture(autouse=True)
def fresh():
    for x in (OBJECTS, STOPS, SLIDERS, LIVES):
        x.clear()
    yield
    for x in (OBJECTS, STOPS, SLIDERS, LIVES):
        x.clear()


# ── the parser ──
@pytest.mark.parametrize(
    ("text", "tree"),
    [
        ("a*sin(x)", ["*", "a", ["sin", "x"]]),
        ("floor(4*a)+2", ["+", ["floor", ["*", 4, "a"]], 2]),
        ("cos(3*t + a)", ["cos", ["+", ["*", 3, "t"], "a"]]),
        ("-x**2", ["neg", ["^", "x", 2]]),
        ("2^-x^2", ["^", 2, ["neg", ["^", "x", 2]]]),
        ("1 + x + a", ["+", 1, "x", "a"]),
        ("1 + (x + a)", ["+", 1, ["+", "x", "a"]]),
        ("x - a - 1", ["-", ["-", "x", "a"], 1]),
        ("atan2(x, a) / pi", ["/", ["atan2", "x", "a"], "pi"]),
        ("-2.5e-1 * e", ["*", -0.25, "e"]),
        ("10", 10),
    ],
)
def test_expressions_parse_into_trees(text, tree):
    assert parse(text, ["a", "x", "t"]) == tree


@pytest.mark.parametrize(
    ("text", "why"),
    [
        ("b*x", "'b' is not a name"),
        ("y", "'y' is not a name"),
        ("foo(x)", "not a function"),
        ("sin(x, 1)", "takes 1"),
        ("pow(x)", "takes 2"),
        ("2x", "operator is missing"),
        ("x.real", "unexpected '.'"),
        ("a[0]", "unexpected '\\['"),
        ('__import__("os")', "unexpected"),
        ("lambda: x", "unexpected"),
        ("x +", "unexpected"),
        ("1e999", "not a finite number"),
        ("+".join(["x"] * 600), "more than 512 nodes"),
        ("sin(" * 40 + "x" + ")" * 40, "more than 32 deep"),
        ("(" * 80 + "x" + ")" * 80, "too deep"),
    ],
)
def test_expressions_past_the_language_or_its_caps_are_refused(text, why):
    with pytest.raises(ValueError, match=why):
        parse(text, ["a", "x"])


# ── declaring ──
def test_a_slider_takes_its_name_from_its_label():
    slider(m.ValueTracker(1), 0, 2, label="k")
    slider(m.ValueTracker(1), 0, 2, label="Speed (m/s)", name="v", digits=1)
    assert [s["entry"]["name"] for s in SLIDERS] == ["k", "v"]
    with pytest.raises(ValueError, match="name"):
        slider(m.ValueTracker(1), 0, 2, label="Speed")
    with pytest.raises(ValueError, match="name"):
        slider(m.ValueTracker(1), 0, 2, label="x")


def test_a_film_has_at_most_8_sliders():
    for i in range(8):
        slider(m.ValueTracker(0), 0, 1, label=f"s{i}")
    with pytest.raises(ValueError, match="at most 8"):
        slider(m.ValueTracker(0), 0, 1, label="s8")


def test_a_live_graph_is_tagged_with_its_tree():
    axes = m.Axes(x_range=[-4, 4], y_range=[-3, 3])
    slider(m.ValueTracker(1), 0.25, 2.5, label="a")
    graph = axes.plot(lambda x: x)
    live(graph, axes=axes, y="a*sin(x)", x=(-4, 4))
    [obj] = LIVES
    assert obj["entry"]["object"] == OBJECTS[0]["id"] == 1
    assert obj["entry"]["y"] == ["*", "a", ["sin", "x"]]
    assert (obj["entry"]["samples"], obj["uses"]) == (600, ["a"])
    with pytest.raises(ValueError, match="'b' is not a name"):
        live(axes.plot(lambda x: x), axes=axes, y="b*x", x=(-1, 1))


# ── the header's rules ──
GRAPH = {
    "object": 1,
    "part": 0,
    "kind": "graph",
    "map": [1, 0, 0, 0, 1, 0],
    "x": [-4, 4],
    "samples": 600,
    "y": ["*", "a", ["sin", "x"]],
}
SLIDER = {"name": "a", "label": "a", "min": 0.25, "max": 2.5, "value": 1, "digits": 2}
OBJS = [{"id": i, "label": ""} for i in range(1, 10)]
LONG = "abcdefghijklmnop"  # a slider name as long as can be


def film(sliders=(SLIDER,), lives=(GRAPH,), **extra) -> bytes:
    return drawn(sliders=list(sliders), live=list(lives), objects=OBJS, **extra)


def test_a_film_with_every_kind_is_valid():
    lives = [
        GRAPH,
        {"object": 2, "kind": "point", "map": [1, 0, 0, 0, 1, 0], "at": [1, "a"]},
        {"object": 3, "kind": "curve", "map": [1, 0, 0, 0, 1, 0], "t": [0, 6.3],
         "samples": 600, "xy": [["cos", "t"], ["sin", ["*", "a", "t"]]]},
        {"object": 4, "kind": "area", "map": [1, 0, 0, 0, 1, 0], "x": [-2, 2],
         "samples": 400, "y": "x"},
        {"object": 5, "kind": "riemann", "map": [1, 0, 0, 0, 1, 0], "x": [-2, 2],
         "n": ["floor", ["*", 4, "a"]], "rule": "mid", "y": "x", "hide": list(range(1, 1001))},
    ]  # fmt: skip
    meta = cmv.validate(film(lives=lives, slides=[[0, 1, "A"], [1, 2, "B"]]))
    assert len(meta["live"]) == 5


@pytest.mark.parametrize(
    ("sliders", "lives", "why"),
    [
        ([SLIDER] * 2, [], "two sliders"),
        ([{**SLIDER, "name": f"s{i}"} for i in range(9)], [], "at most 8"),
        ([{**SLIDER, "name": "pi"}], [], "name"),
        ([{**SLIDER, "name": "A"}], [], "name"),
        ([{**SLIDER, "value": 3}], [], "within"),
        ([{**SLIDER, "digits": 7}], [], "digits"),
        ([{**SLIDER, "section": 0}], [], "section"),
        ([{**SLIDER, "label": "x" * 41}], [], "label"),
        ([SLIDER], [{**GRAPH, "object": 10}], "film's objects"),
        ([SLIDER], [GRAPH, GRAPH], "again"),
        ([SLIDER], [{**GRAPH, "kind": "spiral"}], "kind"),
        ([SLIDER], [{**GRAPH, "map": [1, 0, 0]}], "map"),
        ([SLIDER], [{**GRAPH, "x": [4, -4]}], "range"),
        ([SLIDER], [{**GRAPH, "samples": 10001}], "samples"),
        ([SLIDER], [{**GRAPH, "y": ["*", "b", "x"]}], "'b'"),
        ([SLIDER], [{**GRAPH, "y": ["*", "t", "x"]}], "'t'"),
        ([SLIDER], [{**GRAPH, "y": ["-", "a", "x", 1]}], "3 arguments"),
        ([SLIDER], [{**GRAPH, "y": ["eval", "x"]}], "not an operator"),
        ([SLIDER], [{**GRAPH, "kind": "riemann", "n": "x", "rule": "left"}], "'x'"),
        ([SLIDER], [{**GRAPH, "kind": "riemann", "n": 4, "rule": "trap"}], "rule"),
        ([SLIDER], [{**GRAPH, "hide": [0, 1]}], "hide"),
        ([SLIDER], [{**GRAPH, "hide": [1, 1]}], "hide"),
        ([SLIDER], [{**GRAPH, "hide": [True]}], "hide"),
        ([SLIDER], [{**GRAPH, "hide": list(range(1, 1002))}], "hide"),
        ([SLIDER], [{**GRAPH, "object": i} for i in range(1, 10)] * 8, "at most 64"),
        ([{**SLIDER, "name": LONG}], [{**GRAPH, "object": i, "y": ["+", *[LONG] * 500]}
                                      for i in range(1, 5)], "32768 bytes"),
    ],
)  # fmt: skip
def test_headers_breaking_a_rule_are_refused(sliders, lives, why):
    with pytest.raises(cmv.Invalid, match=why):
        cmv.validate(film(sliders, lives))


def test_a_video_film_has_no_live_objects():
    with pytest.raises(cmv.Invalid, match="drawn"):
        cmv.validate(video(sliders=[SLIDER], live=[]))


# ── exports ──
SCENE = """
import numpy as np
from manimgx import *
from cmv_manimgx import live, slider


class Live(Scene):
    def construct(self):
        self.next_section("First")
        axes = Axes(x_range=[-4, 4, 1], y_range=[-3, 3, 1], x_length=6, y_length=4).shift(LEFT * 3)
        small = Axes(x_range=[-1.5, 1.5], y_range=[-1.5, 1.5], x_length=3, y_length=3).shift(RIGHT * 4)
        self.add(axes, small)
        self.wait(0.2)
        self.next_section("Second")
        a = ValueTracker(1.0)
        slider(a, 0.25, 2.5, label="a")
        f = lambda x: a.get_value() * np.sin(x)
        def rects():
            dx = 4 / (np.floor(4 * a.get_value()) + 2)
            return axes.get_riemann_rectangles(graph, x_range=[-2, 2 - dx / 2], dx=dx)
        graph = always_redraw(lambda: axes.plot(f, x_range=[-4, 4]))
        r = always_redraw(rects)
        area = always_redraw(lambda: axes.get_area(graph, x_range=(-2, 2)))
        dot = always_redraw(lambda: Dot(axes.c2p(1, f(1))))
        curve = always_redraw(lambda: ParametricFunction(
            lambda t: small.c2p(np.cos(3 * t + a.get_value()), np.sin(2 * t)), t_range=[0, TAU]))
        live(graph, axes=axes, y="a*sin(x)", x=(-4, 4))
        live(r, axes=axes, riemann="a*sin(x)", x=(-2, 2), n="floor(4*a)+2")
        live(area, axes=axes, area="a*sin(x)", x=(-2, 2))
        live(dot, axes=axes, at=("1", "a*sin(1)"))
        live(curve, axes=small, xy=("cos(3*t+a)", "sin(2*t)"), t=(0, TAU))
        self.add(graph, r, area, dot, curve)
        self.play(a.animate.set_value(1.5), run_time=0.5)
"""


def export(tmp_path: Path, scene: str) -> subprocess.CompletedProcess:
    (tmp_path / "scene.py").write_text(scene)
    return subprocess.run(
        [sys.executable, "-m", "cmv_manimgx", "export", "scene.py", "-o", "film.cmv",
         "--form", "drawn", "--width", "320", "--height", "180", "--fps", "10"],
        cwd=tmp_path, env=dict(os.environ, PYTHONPATH=str(SRC)), capture_output=True, text=True,
        check=False,
    )  # fmt: skip


def test_a_scene_with_every_kind_exports_its_live_objects(tmp_path):
    run = export(tmp_path, SCENE)
    assert run.returncode == 0, run.stderr
    meta = cmv.validate((tmp_path / "film.cmv").read_bytes())
    assert meta["sliders"] == [{**SLIDER, "value": 1.5, "section": 1}]
    assert [e["kind"] for e in meta["live"]] == [
        "graph",
        "riemann",
        "area",
        "point",
        "curve",
    ]
    assert {e["object"] for e in meta["live"]} == {o["id"] for o in meta["objects"]}
    # the Riemann group's 8 rectangles at a = 1.5: the live path replaces the first, and the
    # page hides the other 7; the others draw one record each
    assert meta["live"][1]["hide"] == list(range(1, 8))
    assert not any("hide" in e for e in meta["live"][:1] + meta["live"][2:])
    assert meta["live"][0]["map"] == [0.75, 0, -3, 0, 0.66666667, 0]


def test_a_live_object_that_disagrees_with_its_scene_fails_the_export(tmp_path):
    run = export(tmp_path, SCENE.replace('y="a*sin(x)"', 'y="a*cos(x)"'))
    assert run.returncode != 0
    assert (
        "live graph (scene.py:" in run.stderr
        and "from its expression at a = " in run.stderr
    )
    assert not (tmp_path / "film.cmv").exists()


ASYMPTOTE = """
from manimgx import *
from cmv_manimgx import live, slider


class Live(Scene):
    def construct(self):
        axes = Axes(x_range=[-4, 4, 1], y_range=[-3, 3, 1], x_length=10, y_length=5.6)
        c = ValueTracker(0.5)
        slider(c, -2, 2, label="c")
        def hyperbola():
            cv = c.get_value()
            left = axes.plot(lambda x: 1 / (x - cv), x_range=[-4, cv - 1 / 12])
            left.append_vectorized_mobject(axes.plot(lambda x: 1 / (x - cv), x_range=[cv + 1 / 12, 4]))
            return left
        curve = always_redraw(hyperbola)
        live(curve, axes=axes, y="1/(x-c)", x=(-4, 4))
        self.add(axes, curve)
        self.wait(0.2)
"""


def test_a_graph_broken_at_its_asymptote_checks_against_what_shows(tmp_path):
    # the expression's legs run far off the frame toward x = c; the scene's stop past its
    # edge: only what shows is compared, with Capy's breaks (films/live.ts FAR, LEAP)
    run = export(tmp_path, ASYMPTOTE)
    assert run.returncode == 0, run.stderr


# ── Capy's shared vectors (server/internal/cmvfile/testdata/live-vectors.json, copied) ──
VECTORS = json.loads((Path(__file__).parent / "live-vectors.json").read_text())


@pytest.mark.parametrize("vector", VECTORS, ids=[v["name"] for v in VECTORS])
def test_the_live_rules_agree_with_capys_vectors(vector):
    meta = {
        "form": "drawn",
        "slides": [[0, 1, "A"], [1, 2, "B"], [2, 3, "C"]],
        "objects": [{"id": i} for i in range(1, 10)],
        "sliders": vector["sliders"],
        "live": vector["live"],
    }
    if vector["ok"]:
        cmv.check_live(meta)
    else:
        with pytest.raises(cmv.Invalid):
            cmv.check_live(meta)


def test_a_slider_may_not_take_an_ops_name():
    with pytest.raises(ValueError, match="name"):
        slider(m.ValueTracker(0), 0, 1, label="neg")


def test_the_byte_budget_is_counted_as_javascript_writes_json():
    assert cmv.js_number(1e16) == "10000000000000000"
    assert cmv.js_number(1.5e-6) == "0.0000015"
    assert cmv.js_number(1e21) == "1e+21"
    assert cmv.js_size([{"label": "é", "x": [1.0, 2.5]}]) == len(
        '[{"label":"é","x":[1,2.5]}]'.encode()
    )


# ── rungs 4 and 5: an implicit curve, a field, streamlines and surfaces ──
RUNGS = """
import numpy as np
from manimgx import *
from cmv_manimgx import live, slider


class Live(ThreeDScene):
    def construct(self):
        self.next_section("Flat")
        a = ValueTracker(1.0)
        slider(a, 0.5, 2, label="a")
        axes = Axes(x_range=[-3, 3, 1], y_range=[-3, 3, 1], x_length=6, y_length=6)
        level = always_redraw(lambda: axes.plot_implicit_curve(
            lambda x, y: x**2 + y**2 - a.get_value(), min_depth=7, max_quads=4000))
        field = always_redraw(lambda: ArrowVectorField(
            lambda p: np.array([-p[1], a.get_value() * p[0], 0]) / 2, color=BLUE,
            x_range=[-5.5, 5.5, 1], y_range=[-2.5, 2.5, 1]))
        lines = always_redraw(lambda: StreamLines(
            lambda p: np.array([p[1], -a.get_value() * p[0], 0]), color=RED,
            x_range=[-3, 3, 2], y_range=[-2, 2, 2], noise_factor=0, padding=1, virtual_time=2))
        live(level, axes=axes, implicit="x^2 + y^2 - a", x=(-3, 3), y=(-3, 3), grid=(120, 120))
        live(field, axes=None, field=("-y/2", "a*x/2"), x=(-5.5, 5.5), y=(-2.5, 2.5), arrows=(12, 6))
        live(lines, axes=None, stream=("y", "-a*x"), x=(-3, 3), y=(-2, 2), lines=(4, 3), box=(-4, 4, -3, 3))
        self.add(axes, level, field, lines)
        self.wait(0.2)
        self.next_section("Deep")
        self.clear()
        self.set_camera_orientation(phi=60 * DEGREES, theta=-45 * DEGREES)
        b = ValueTracker(1.0)
        slider(b, 0.5, 1.5, label="b")
        three = ThreeDAxes(x_range=[-2, 2], y_range=[-2, 2], z_range=[-2, 2], x_length=4, y_length=4, z_length=4)
        wave = always_redraw(lambda: Surface(
            lambda u, v: three.c2p(u, v, b.get_value() * np.sin(u) * np.cos(v)),
            u_range=[-2, 2], v_range=[-2, 2], resolution=(16, 16), checkerboard_colors=False
        ).set_fill_by_value(three, colorscale=[(BLUE, -1.5), (YELLOW, 1.5)]))
        ring = always_redraw(lambda: Surface(
            lambda u, v: np.array([np.cos(u), np.sin(u), b.get_value() * v]),
            u_range=[0, TAU], v_range=[-1, 1], resolution=(24, 4), checkerboard_colors=False))
        live(wave, axes=three, z="b*sin(x)*cos(y)", x=(-2, 2), y=(-2, 2), colormap=(-1.5, 1.5))
        live(ring, axes=None, xyz=("cos(u)", "sin(u)", "b*v"), u=(0, TAU), v=(-1, 1), grid=(48, 8))
        self.add(three, wave, ring)
        self.wait(0.2)
"""


def test_a_scene_with_every_new_kind_exports_its_live_objects(tmp_path):
    run = export(tmp_path, RUNGS)
    assert run.returncode == 0, run.stderr
    meta = cmv.validate((tmp_path / "film.cmv").read_bytes())
    kinds = {e["kind"]: e for e in meta["live"]}
    assert list(kinds) == ["implicit", "field", "stream", "surface", "surface_uv"]
    # a field draws in its first arrow's tip, hiding the rest: 72 arrows of two records
    assert kinds["field"]["part"] == 1 and len(kinds["field"]["hide"]) == 143
    assert kinds["field"]["length"] == parse("0.45/(1+exp(-r))", ["r"])
    assert kinds["stream"]["steps"] == 41
    assert kinds["surface"]["grid"] == [16, 16] and len(kinds["surface"]["map"]) == 12
    assert kinds["surface_uv"]["map"] == [1, 0, 0, 0, 0, 1, 0, 0, 0, 0, 1, 0]


@pytest.mark.parametrize(
    ("change", "why"),
    [
        (('field=("-y/2", "a*x/2")', 'field=("y/2", "a*x/2")'), "live field"),
        (('stream=("y", "-a*x")', 'stream=("y", "-a*a*x")'), "live stream"),
        (('z="b*sin(x)*cos(y)"', 'z="b*cos(x)*cos(y)"'), "live surface"),
        (("colormap=(-1.5, 1.5)", "colormap=(-1, 1)"), "colormap="),
        (("checkerboard_colors=False))", "))"), "checkerboard"),
    ],
)
def test_a_new_kind_that_disagrees_with_its_scene_fails_the_export(
    tmp_path, change, why
):
    run = export(tmp_path, RUNGS.replace(*change))
    assert run.returncode != 0
    assert why in run.stderr, run.stderr[-2000:]


# ── addendum 2: styles and numbers ──
STYLES = """
import numpy as np
from manimgx import *
from cmv_manimgx import live, slider


class Live(Scene):
    def construct(self):
        a = ValueTracker(1.0)
        slider(a, 0.5, 2, label="a")
        m = ValueTracker(6)
        slider(m, 2, 20, label="n", name="m", digits=0)
        axes = Axes(x_range=[-0.5, 3.5, 1], y_range=[-0.5, 2.5, 1], x_length=6, y_length=4)
        f = axes.plot(lambda x: 1 + x / 3, x_range=[0, 3])
        def rects():
            dx = 3 / np.floor(m.get_value())
            return axes.get_riemann_rectangles(f, x_range=[0, 3 - dx / 2], dx=dx, color=(BLUE, YELLOW))
        bars = always_redraw(rects)
        line = always_redraw(lambda: axes.plot(lambda x: a.get_value() * x, x_range=[0, 2]))
        area = always_redraw(lambda: axes.get_area(line, x_range=(0, 2), opacity=a.get_value() / 2))
        ring = always_redraw(lambda: Circle(radius=0.5, stroke_width=2 * a.get_value()).shift(RIGHT * 4))
        value = always_redraw(lambda: DecimalNumber(2 * a.get_value(), num_decimal_places=2).to_corner(UR))
        field = always_redraw(lambda: ArrowVectorField(
            lambda p: np.array([-p[1], a.get_value() * p[0], 0]) / 2, x_range=[-5.5, 5.5, 1], y_range=[-2.5, 2.5, 1]))
        live(bars, axes=axes, riemann="1 + x/3", x=(0, 3), n="floor(m)")
        live(area, axes=axes, area="a*x", x=(0, 2), style={"fill_opacity": "a/2"})
        live(ring, style={"stroke_width": "2*a"})
        live(value, number="s", outputs={"s": (area, "area")}, edge=UR)  # to_corner keeps UR
        live(field, field=("-y/2", "a*x/2"), x=(-5.5, 5.5), y=(-2.5, 2.5), arrows=(12, 6))
        self.add(axes, f, bars, line, area, ring, value, field)
        self.wait(0.2)
"""


def test_styles_and_numbers_export_with_the_scenes_own_colours(tmp_path):
    run = export(tmp_path, STYLES)
    assert run.returncode == 0, run.stderr
    meta = cmv.validate((tmp_path / "film.cmv").read_bytes())
    riemann, area, ring, value, field = meta["live"]
    # the Riemann sum's two colours and the field's by length, recorded as gradients
    fill = riemann["style"]["fill"]
    assert fill["mix"] == "oklab" and fill["stops"] == [
        [round(c, 6) for c in m.BLUE.to_rgb()],
        [round(c, 6) for c in m.YELLOW.to_rgb()],
    ]
    assert (
        field["style"]["fill"]["mix"] == "srgb"
        and len(field["style"]["fill"]["stops"]) == 4
    )
    assert area["style"] == {"fill_opacity": ["/", "a", 2]}
    assert ring["kind"] == "style" and "map" not in ring and "hide" not in ring
    # the number reads the area's size, drawn in its first record, its others hidden
    assert value["from"] == {
        "s": {"object": area["object"], "part": 0, "output": "area"}
    }
    assert value["value"] == "s" and value["digits"] == 2 and value["edge"] == [1, 1]
    assert value["hide"] == [1, 2, 3] and set(value["glyphs"]) == set("0123456789-.,")


@pytest.mark.parametrize(
    ("change", "why"),
    [
        (
            ('style={"fill_opacity": "a/2"}', 'style={"fill_opacity": "a/3"}'),
            "fill_opacity",
        ),
        (
            ('style={"stroke_width": "2*a"}', 'style={"stroke_width": "3*a"}'),
            "stroke_width",
        ),
        (("DecimalNumber(2 * a", "DecimalNumber(3 * a"), "live number"),
    ],
)
def test_a_style_or_number_that_disagrees_with_its_scene_fails_the_export(
    tmp_path, change, why
):
    run = export(tmp_path, STYLES.replace(*change))
    assert run.returncode != 0
    assert why in run.stderr, run.stderr[-2000:]


def test_gradients_mix_as_manimgx_does():
    from cmv_manimgx.styles import gradient_at

    stops = [m.BLUE.to_rgb(), m.GREEN.to_rgb(), m.YELLOW.to_rgb()]
    for k, c in enumerate(m.color_gradient([m.BLUE, m.GREEN, m.YELLOW], 7)):
        assert np.allclose(gradient_at(stops, "oklab", k / 6), c.to_rgb(), atol=1e-6)


def test_numbers_are_written_as_capy_writes_them():
    from cmv_manimgx.styles import number_text

    e = {"digits": 2, "sign": False, "commas": True}
    assert [number_text(v, e) for v in (0.125, -0.004, 1234567.891, float("nan"))] == [
        "0.12",
        "0.00",
        "1,234,567.89",
        None,
    ]


def test_a_number_kept_at_another_edge_than_its_scene_fails_the_export(tmp_path):
    run = export(tmp_path, STYLES.replace(", edge=UR)", ")"))
    assert run.returncode != 0
    assert "where Capy lays it out" in run.stderr, run.stderr[-2000:]


def test_a_riemann_sum_whose_colours_are_no_gradient_keeps_one_paint(tmp_path):
    # SCENE's sum goes below the axis, where show_signed_area inverts a rectangle's colour
    run = export(tmp_path, SCENE)
    assert run.returncode == 0, run.stderr
    assert "its colours aren't one gradient" in run.stderr
    meta = cmv.validate((tmp_path / "film.cmv").read_bytes())
    assert "style" not in meta["live"][1]
    # three colours aren't the two-colour gradient the exporter guesses: pass style= for them
    run = export(
        tmp_path, STYLES.replace("color=(BLUE, YELLOW)", "color=(BLUE, GREEN, YELLOW)")
    )
    assert run.returncode == 0, run.stderr
    assert "style" not in cmv.validate((tmp_path / "film.cmv").read_bytes())["live"][0]


# ── addendum 3: designs ──
def test_an_lsystems_growth_is_counted_as_its_expansion():
    from cmv_manimgx.designs import expand

    rules = {"F": "F+G", "G": "F-G[f]"}
    for depth in range(6):
        word = expand("F", rules, depth)
        longest, steps = cmv.lsystem_growth("F", rules, depth)
        assert longest == max(len(expand("F", rules, k)) for k in range(depth + 1))
        assert steps == max(
            sum(c in "FG" for c in expand("F", rules, k)) for k in range(depth + 1)
        )
        assert len(word) <= longest


def test_the_chaos_game_draws_mulberry32s_points():
    from cmv_manimgx.designs import chaos, mulberry32

    # JavaScript's mulberry32 from seed 1 (Capy's)
    r = mulberry32(1)
    assert [r(), r(), r()] == [
        0.6270739405881613,
        0.002735721180215478,
        0.5274470399599522,
    ]
    # two maps halving toward 0 and 1, picked by weight 1:3: the first u = 0.627 picks the second
    p = chaos([[0.5, 0, 0, 0.5, 0, 0], [0.5, 0, 0, 0.5, 0.5, 0]], [1, 3], 2, 0, 1)
    assert p.tolist() == [[0.5, 0.0], [0.25, 0.0]]


DESIGNS = """
from manimgx import *
from cmv_manimgx import live, slider
from cmv_manimgx.designs import IFS, LSystem

MAPS = lambda s: [[0.5, 0, 0, 0.5, 1, 0], [0.5, 0, 0, 0.5, s + 1, 0], [0.5, 0, 0, 0.5, s / 2 + 1, s * 0.866]]


class Live(Scene):
    def construct(self):
        a = ValueTracker(25.0)
        slider(a, 15, 40, label="a")
        n = ValueTracker(3)
        slider(n, 1, 4, label="n", digits=0)
        s = ValueTracker(1.0)
        slider(s, 0.5, 1.5, label="s")
        tree = always_redraw(lambda: LSystem("F", {"F": "F[+F]F[-F]F"}, angle=a.get_value(),
            depth=int(n.get_value()), step=3 / 3 ** int(n.get_value()), start=(-3, -3)))
        cloud = always_redraw(lambda: IFS(MAPS(s.get_value()), [1, 1, 1], points=3000,
            stroke_width=2))
        live(tree, lsystem={"axiom": "F", "rules": {"F": "F[+F]F[-F]F"}, "angle": "a",
            "depth": "floor(n)", "step": "3/3^d", "start": ("-3", "-3")})
        live(cloud, ifs={"maps": [["0.5", "0", "0", "0.5", "1", "0"], ["0.5", "0", "0", "0.5", "s+1", "0"],
            ["0.5", "0", "0", "0.5", "s/2+1", "s*0.866"]], "weights": ["1", "1", "1"], "points": 3000})
        self.add(tree, cloud)
        self.wait(0.2)
"""


def test_designs_export_as_the_turtle_and_chaos_game_draw_them(tmp_path):
    run = export(tmp_path, DESIGNS)
    assert run.returncode == 0, run.stderr
    meta = cmv.validate((tmp_path / "film.cmv").read_bytes())
    tree, cloud = meta["live"]
    assert tree["kind"] == "lsystem" and tree["map"] == [1, 0, 0, 0, 1, 0]
    # n reaches 4: the deepest depth its sliders give
    assert tree["max_depth"] == 4 and tree["depth"] == ["floor", "n"]
    assert cloud["kind"] == "ifs" and cloud["seed"] == 1 and cloud["skip"] == 20


@pytest.mark.parametrize(
    ("change", "why"),
    [
        (('"angle": "a"', '"angle": "a+20"'), "live lsystem"),
        (('"s+1", "0"]', '"s+1.2", "0"]'), "live ifs"),
    ],
)
def test_a_design_that_disagrees_with_its_scene_fails_the_export(tmp_path, change, why):
    run = export(tmp_path, DESIGNS.replace(*change))
    assert run.returncode != 0
    assert why in run.stderr, run.stderr[-2000:]


def test_an_lsystem_that_outgrows_the_caps_is_refused_at_declaring():
    slider(m.ValueTracker(1), 0, 9, label="k")
    with pytest.raises(ValueError, match="grows past"):
        live(m.VMobject(), lsystem={"axiom": "F", "rules": {"F": "F+F-F-F+F"},
             "angle": "90", "depth": "floor(k)", "step": "1"})  # fmt: skip


def test_a_fractal_picture_escapes_and_converges_as_capy_draws_it():
    from cmv_manimgx.designs import picture

    black, white = [0, 0, 0], [1, 1, 1]
    # the Mandelbrot set's middle never escapes; far out escapes at once: n = 0, ν < 1
    m = picture("mandelbrot", [-0.1, 0.1, -0.1, 0.1], (1, 1), colors=[black, white],
                inside=[0, 0, 1], iterations=50)  # fmt: skip
    assert m.tolist() == [[[0, 0, 255]]]
    # z^2 - 1 by Newton from 2: converges to the root 1 at angle 0, the first colour
    n = picture("newton", [1.5, 2.5, -0.5, 0.5], (1, 1), colors=[white, black],
                inside=black, iterations=40, coefficients=[[1, 0], [0, 0], [-1, 0]])  # fmt: skip
    assert n.tolist() == [[[255, 255, 255]]]
    # a field half way through its range mixes its two colours
    f = picture("field", [0, 1, 0, 1], (1, 1), colors=[black, white], inside=black,
                f=lambda x, y: x, range=(0, 1))  # fmt: skip
    assert f.tolist() == [[[128, 128, 128]]]


FRACTAL = """
from manimgx import *
from cmv_manimgx import live, slider
from cmv_manimgx.designs import Fractal

COLORS = [[0.05, 0.05, 0.2], [0.2, 0.5, 0.9], [1, 0.9, 0.5]]


class Live(Scene):
    def construct(self):
        a = ValueTracker(-0.8)
        slider(a, -0.9, -0.6, label="a")
        image = always_redraw(lambda: Fractal("julia", (-1.6, 1.6, -0.9, 0.9), (-3.2, 3.2, -1.8, 1.8),
                              pixels=(96, 54), c=(a.get_value(), 0.156), iterations=80,
                              colors=COLORS, inside=[0, 0, 0]))
        live(image, fractal={"kernel": "julia", "window": ("-1.6", "1.6", "-0.9", "0.9"),
             "c": ("a", "0.156"), "iterations": 80, "colors": COLORS, "inside": [0, 0, 0]})
        self.add(image)
        self.wait(0.2)
"""


def test_a_fractal_exports_with_its_images_box(tmp_path):
    run = export(tmp_path, FRACTAL)
    assert run.returncode == 0, run.stderr
    (julia,) = cmv.validate((tmp_path / "film.cmv").read_bytes())["live"]
    assert julia["kind"] == "fractal" and "map" not in julia
    assert julia["box"] == [-3.2, 3.2, -1.8, 1.8] and julia["c"] == ["a", 0.156]
    assert julia["power"] == 2 and julia["cycle"] == 32


def test_a_fractal_that_disagrees_with_its_scene_fails_the_export(tmp_path):
    run = export(
        tmp_path, FRACTAL.replace('"c": ("a", "0.156")', '"c": ("a+0.1", "0.156")')
    )
    assert run.returncode != 0
    assert "live fractal" in run.stderr, run.stderr[-2000:]


def test_a_fractal_is_checked_across_the_sliders_its_kernel_reads(tmp_path):
    # the scene's c stays at the slider's first value; the entry's follows it
    run = export(
        tmp_path, FRACTAL.replace("c=(a.get_value(), 0.156)", "c=(-0.8, 0.156)")
    )
    assert run.returncode != 0
    assert "live fractal" in run.stderr, run.stderr[-2000:]


def test_an_iterate_picture_escapes_first_counts_overflow_as_escaped_and_converges():
    from cmv_manimgx.designs import picture

    black, white = [0, 0, 0], [1, 1, 1]
    ship = lambda z, c, w, p: (abs(z.real) + 1j * abs(z.imag)) ** 2 + c
    # Burning Ship's middle never escapes
    m = picture("iterate", [-0.1, 0.1, -0.1, 0.1], (1, 1), colors=[black, white],
                inside=[0, 0, 1], iterations=50, z0=0, c=lambda p: p, step=ship,
                stop={"escape": 16})  # fmt: skip
    assert m.tolist() == [[[0, 0, 255]]]
    # z overflows at step 1, before it is ever past the radius: escaped by its count,
    # 1 / cycle 4 a quarter of the way round two colours
    o = picture("iterate", [0, 1, 0, 1], (1, 1), colors=[black, white], inside=[0, 0, 1],
                iterations=10, cycle=4, z0=1, c=0, step=lambda z, c, w, p: z * 1e300 + 1,
                stop={"escape": 16})  # fmt: skip
    assert o.tolist() == [[[128, 128, 128]]]
    # Nova from z0 = 1 with c = 0 is at its root at once: converged at count 0
    nova = lambda z, c, w, p: z - (z**3 - 1) / (3 * z**2) + c
    n = picture("iterate", [0, 1, 0, 1], (1, 1), colors=[white, black], inside=black,
                iterations=40, z0=1, c=0, step=nova,
                stop={"converge": 1e-6, "color": "count"})  # fmt: skip
    assert n.tolist() == [[[255, 255, 255]]]


def test_a_step_that_reads_no_pixel_converges_everywhere_at_once():
    from cmv_manimgx.designs import picture

    black, white = [0, 0, 0], [1, 1, 1]
    # z <- i from z0 = i: converged at count 0, coloured by i's angle (a quarter turn)
    a = picture("iterate", [0, 1, 0, 1], (2, 1), colors=[black, white], inside=[0, 0, 1],
                iterations=5, z0=1j, c=0, step=lambda z, c, w, p: 1j,
                stop={"converge": 1e-6, "color": "angle"})  # fmt: skip
    assert a.tolist() == [[[128, 128, 128], [128, 128, 128]]]


def test_a_complex_tree_evaluates_as_its_numpy_formula():
    from cmv_manimgx.designs import complex_value

    z = np.array([0.3 - 0.7j, -1.1 + 0.2j])
    tree = parse(
        "conj(z)^3 / (exp(z) - i) + sin(re(z)) * cosh(im(z)) - abs(z) + sinh(-z) * cos(w)^k",
        ["z", "w", "k", "i"], cmv.COMPLEX_FUNCTIONS, cmv.LIVE["complex_nodes"])  # fmt: skip
    got = complex_value(tree, {"z": z, "w": 2 * z, "k": 1.6})
    want = (np.conj(z) ** 3 / (np.exp(z) - 1j) + np.sin(z.real) * np.cosh(z.imag) - np.abs(z)
            + np.sinh(-z) * np.cos(2 * z) ** 2)  # fmt: skip
    assert np.allclose(got, want)


def test_an_iterate_fractal_refuses_a_branch_cut_at_declaring():
    slider(m.ValueTracker(2), 2, 4, label="n")
    with pytest.raises(ValueError, match="ln"):
        live(m.ImageMobject(np.zeros((2, 2, 3), np.uint8)), fractal={
            "kernel": "iterate", "window": ("-2", "1", "-1", "1"), "z0": "0", "c": "p",
            "step": "ln(z)^n + c", "stop": {"escape": 16}, "colors": [[0, 0, 0], [1, 1, 1]],
            "inside": [0, 0, 0]})  # fmt: skip


SHIP = """
from manimgx import *
from cmv_manimgx import live, slider
from cmv_manimgx.designs import Fractal

COLORS = [[0.05, 0.05, 0.2], [0.2, 0.5, 0.9], [1, 0.9, 0.5]]


class Live(Scene):
    def construct(self):
        n = ValueTracker(2)
        slider(n, 2, 4, label="n", digits=0)
        image = always_redraw(lambda: Fractal("iterate", (-2.5, 1.5, -1.3, 0.6), (-3.2, 3.2, -1.8, 1.8),
            pixels=(96, 54), z0=0, c=lambda p: p, iterations=80, stop={"escape": 16},
            degree=round(n.get_value()), colors=COLORS, inside=[0, 0, 0],
            step=lambda z, c, w, p, n=round(n.get_value()): (abs(z.real) + 1j*abs(z.imag))**n + c))
        live(image, fractal={"kernel": "iterate", "window": ("-2.5", "1.5", "-1.3", "0.6"),
             "z0": "0", "c": "p", "step": "(abs(re(z)) + i*abs(im(z)))^n + c",
             "stop": {"escape": 16}, "degree": "n", "iterations": 80, "colors": COLORS,
             "inside": [0, 0, 0]})
        self.add(image)
        self.wait(0.2)
"""


def test_an_iterate_fractal_exports_its_complex_trees(tmp_path):
    run = export(tmp_path, SHIP)
    assert run.returncode == 0, run.stderr
    (ship,) = cmv.validate((tmp_path / "film.cmv").read_bytes())["live"]
    assert ship["kernel"] == "iterate" and ship["degree"] == "n" and ship["z0"] == 0
    assert ship["step"] == ["+", ["^", ["+", ["abs", ["re", "z"]], ["*", "i", ["abs", ["im", "z"]]]], "n"], "c"]  # fmt: skip


def test_an_iterate_fractal_that_disagrees_with_its_scene_fails_the_export(tmp_path):
    run = export(tmp_path, SHIP.replace('^n + c"', '^n + c + 0.1"'))
    assert run.returncode != 0
    assert "live fractal" in run.stderr, run.stderr[-2000:]
