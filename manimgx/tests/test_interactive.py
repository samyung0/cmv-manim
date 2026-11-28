"""interactive(): what it writes into the objects' note."""

import manimgx as m
import pytest

from cmv_manimgx import interactive
from cmv_manimgx.interactive import ALONG, OBJECTS, STOPS, TAG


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
