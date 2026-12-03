"""interactive(): what it writes into the objects' note; interactive_view(): a film kept drawn."""

import json
import os
import subprocess
import sys
from pathlib import Path

import manimgx as m
import pytest

from cmv_manimgx import interactive
from cmv_manimgx.interactive import ALONG, OBJECTS, STOPS, TAG

SRC = Path(__file__).resolve().parents[1] / "src"


@pytest.fixture(autouse=True)
def fresh():
    OBJECTS.clear()
    STOPS.clear()
    yield
    OBJECTS.clear()
    STOPS.clear()


def test_constraints_go_into_the_note_in_scene_units():
    dot = m.Dot(m.ORIGIN)
    ring = m.Circle(radius=0.3).move_to(m.RIGHT * 2)
    curve = m.Line(m.LEFT, m.RIGHT)
    interactive(
        dot,
        label="Drag",
        along=curve,
        within=(-3, -2, 3, 2),
        snap=0.5,
        step=15,
        target=ring,
        tolerance=0.25,
        pivot=(1, 1),
    )
    [entry] = OBJECTS
    assert entry["id"] == 1 and entry["label"] == "Drag" and entry["move"]
    assert len(entry["along"]) == ALONG + 1
    assert entry["along"][0] == [-1.0, 0.0, 0.0]
    assert entry["along"][-1] == [1.0, 0.0, 0.0]
    assert entry["within"] == [-3.0, -2.0, 3.0, 2.0]
    assert (entry["snap"], entry["step"]) == (0.5, 15.0)
    assert (entry["target"], entry["tolerance"]) == ([2.0, 0.0, 0.0], 0.25)
    assert entry["pivot"] == [1.0, 1.0, 0.0]
    assert all(getattr(x, TAG) == 1 for x in dot.get_family())


def test_followers_are_objects_that_follow_their_leader():
    triangle, label = m.Triangle(), m.Text("A")
    interactive(triangle, rotate=True, followers=[label])
    leader, follower = OBJECTS
    assert leader["followers"] == [follower["id"]]
    assert follower["follows"] == leader["id"]
    assert not (follower["move"] or follower["rotate"] or follower["scale"])


def test_a_value_dragged_between_stops():
    tracker = m.ValueTracker(1)
    interactive(tracker, values=[1, 2, 3], handle=m.RIGHT, label="Width")
    [entry] = OBJECTS
    assert entry["values"] == [1.0, 2.0, 3.0] and entry["move"] is False
    assert STOPS[0]["tracker"] is tracker


def test_a_target_needs_its_tolerance():
    with pytest.raises(ValueError, match="tolerance"):
        interactive(m.Dot(), target=m.ORIGIN)


def test_a_marked_view_keeps_the_film_drawn(tmp_path):
    (tmp_path / "scene.py").write_text(
        "from manimgx import *\n"
        "from cmv_manimgx import interactive_view\n"
        "class Turn(ThreeDScene):\n"
        "    def construct(self):\n"
        "        interactive_view()\n"
        "        self.set_camera_orientation(phi=60 * DEGREES, theta=-45 * DEGREES)\n"
        "        self.play(Create(Cube()), run_time=0.5)\n"
    )
    run = subprocess.run(
        [sys.executable, "-m", "cmv_manimgx", "export", "scene.py", "-o", "film.cmv",
         "--width", "320", "--height", "180", "--fps", "10", "--json"],
        cwd=tmp_path, env=dict(os.environ, PYTHONPATH=str(SRC)), capture_output=True, text=True,
        check=False,
    )  # fmt: skip
    assert run.returncode == 0, run.stderr
    summary = json.loads(run.stdout.splitlines()[-1])
    # auto made the drawn form only: no video to compare it with
    assert summary["form"] == "drawn" and "video_MB" not in summary
