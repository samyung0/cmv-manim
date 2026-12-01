from pathlib import Path

import pytest
from cmv_manimgx import cmv

from cmv_manimgl.export import export

SCENE = '''
from manimlib import *


class Shapes(Scene):
    def construct(self):
        square = Square().set_fill(BLUE, 0.5)
        self.add(square)
        self.play(Write(Text("Hi")), run_time=0.5)
        self.next_section("move")
        self.play(square.animate.shift(RIGHT), run_time=0.5)
        self.next_section("zoom")
        self.play(self.frame.animate.scale(0.5), run_time=0.3)
'''


@pytest.fixture
def scene(tmp_path) -> Path:
    path = tmp_path / "shapes.py"
    path.write_text(SCENE)
    return path


@pytest.mark.parametrize("form", ["drawn", "video"])
def test_a_text_and_shape_scene_exports_and_validates(scene, settings, form):
    out = scene.with_suffix(f".{form}.cmv")
    summary = export(str(scene), str(out), settings=settings(form))
    meta = cmv.validate(out.read_bytes())
    assert meta["form"] == form
    assert meta["frames"] == summary["frames"] == 13
    assert summary["not_drawn"] == []


def test_next_section_makes_slides(scene, settings):
    out = scene.with_suffix(".cmv")
    export(str(scene), str(out), settings=settings("auto"))
    slides = cmv.validate(out.read_bytes())["slides"]
    assert [s[2] for s in slides] == ["unnamed", "move", "zoom"]
    assert [s[0] for s in slides] == [0.0, 0.5, 1.0]
    assert slides[-1][1] == pytest.approx(1.3)
