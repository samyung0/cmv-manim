"""Objects a film's viewer may hold: move, turn or scale, while the film is paused.

    from cmv_manimgx import interactive
    interactive(triangle, move=True, rotate=True, label="Drag the triangle")

It only tags the mobject (its whole family, as one object); the scene stays plain Manim code and
renders as before without the exporter. The exporter records which records each object draws
(cmv.py: the director's note's "objects", and OWNERS), and Capy's player lets the viewer pose them.

What the viewer may do can be bounded; these go into the note, in scene units, and the page keeps
them (the engine only passes them on):

    along=curve           the object moves only along a VMobject (sampled as a polyline)
    within=axes           it stays within a rectangle (a mobject's box, or (x0, y0, x1, y1))
    snap=1                its moves snap to a grid of this step
    step=15               its turns snap to steps of this many degrees
    target=ring, tolerance=0.25
                          the place it should be put (a point, or a mobject's centre), and how
                          far from it counts; the page checks it

and the engine keeps these:

    pivot=point           it turns and scales about this point of the scene, not its centre
    followers=[label]     these mobjects take its pose rigidly (each is tagged as an object that
                          follows it: grabbing one grabs the leader); they must not be in its
                          family

A value the viewer drags between precomputed stops:

    interactive(tracker, values=[1, 2, 3], handle=lambda: rect.get_right(), label="Drag the edge")

The exporter renders the section's last frame once per value (the tracker set to it and the
scene's updaters run), as stops the page shows while the viewer drags; `handle` is where the
viewer grabs it, per stop: a point (the same for all), a mobject (its centre) or a function of
no arguments returning a point. The stops are taken at the end of the section in which
`interactive` is called.

A 3D view the viewer is meant to turn:

    interactive_view()

A drawn film's 3D view can always be orbited and zoomed, but `--form auto` keeps the smaller
form, and a video can't be turned. The mark keeps the film drawn, as an interactive object does;
it is opt-in, and an unmarked film's form stays the smaller.
"""

from collections.abc import Callable, Sequence

import numpy as np
from manimgx import DL, UR, Mobject

# the objects tagged so far, in order: their ids are 1, 2, …
OBJECTS: list[dict] = []
# the values objects whose stops are not rendered yet: their object, tracker and handle
STOPS: list[dict] = []
# whether the scene marked its view as one to turn (interactive_view)
VIEW = {"marked": False}
TAG = "_cmv_object"  # on each member of a tagged family: its object's id
ALONG = 64  # segments a curve to move along is sampled in


def point(p) -> list[float]:
    """A point of the scene, as the note has it: [x, y, z], rounded to a ten-thousandth."""
    if isinstance(p, Mobject):
        p = p.get_center()
    a = np.asarray(p, float).ravel()
    if a.shape not in ((2,), (3,)) or not np.isfinite(a).all():
        raise ValueError(f"a point is two or three finite numbers, not {p!r}")
    return [round(float(x), 4) for x in (*a, 0.0)[:3]]


def positive(name: str, x) -> float:
    if not isinstance(x, (int, float)) or isinstance(x, bool) or not x > 0:
        raise ValueError(f"{name} is a positive number, not {x!r}")
    return float(x)


def tag(mob, id: int) -> None:
    for m in mob.get_family():
        m.__dict__[TAG] = id
        m.__dict__.pop("_film_record", None)  # its record is made again, tagged


def add(entry: dict) -> int:
    if len(OBJECTS) >= 0xFFFF:
        raise ValueError("a film has at most 65535 interactive objects")
    entry["id"] = len(OBJECTS) + 1
    OBJECTS.append(entry)
    return entry["id"]


def interactive_view() -> None:
    """Mark the scene's view as one its viewer may turn: the film is exported drawn."""
    VIEW["marked"] = True


def interactive(
    mob,
    move: bool = True,
    rotate: bool = False,
    scale: bool = False,
    label: str = "",
    *,
    along: Mobject | None = None,
    within: Mobject | Sequence[float] | None = None,
    snap: float | None = None,
    step: float | None = None,
    target: Mobject | Sequence[float] | None = None,
    tolerance: float | None = None,
    pivot: Sequence[float] | None = None,
    followers: Sequence[Mobject] = (),
    values: Sequence[float] | None = None,
    handle: Mobject | Sequence[float] | Callable[[], Sequence[float]] | None = None,
):
    """Tag `mob` (and its family) as one object its viewer may hold. Returns `mob`."""
    if not isinstance(label, str) or len(label) > 200:
        raise ValueError(
            "an interactive object's label is a string of at most 200 characters"
        )
    entry: dict = {
        "label": label,
        "move": bool(move),
        "rotate": bool(rotate),
        "scale": bool(scale),
    }
    if along is not None:
        if not along.has_points():
            raise ValueError("`along` is a curve with points")
        entry["along"] = [
            point(along.point_from_proportion(i / ALONG)) for i in range(ALONG + 1)
        ]
    if within is not None:
        if isinstance(within, Mobject):
            (x0, y0, _), (x1, y1, _) = within.get_corner(DL), within.get_corner(UR)
        else:
            x0, y0, x1, y1 = (float(x) for x in within)
        if not x0 < x1 or not y0 < y1:
            raise ValueError(
                "`within` is a rectangle (x0, y0, x1, y1), x0 < x1, y0 < y1"
            )
        entry["within"] = [round(float(x), 4) for x in (x0, y0, x1, y1)]
    if snap is not None:
        entry["snap"] = positive("`snap`", snap)
    if step is not None:
        entry["step"] = positive("`step`", step)
    if (target is None) != (tolerance is None):
        raise ValueError("a target needs its tolerance, and a tolerance its target")
    if target is not None:
        entry["target"] = point(target)
        entry["tolerance"] = positive("`tolerance`", tolerance)
    if pivot is not None:
        entry["pivot"] = point(pivot)
    if (values is None) != (handle is None):
        raise ValueError("stops' values need their handle, and a handle its values")
    if values is not None:
        if move is not True or rotate or scale:
            raise ValueError(
                "a value dragged between stops is not moved, turned or scaled"
            )
        if not 2 <= len(values) <= 64:
            raise ValueError("an object has 2 to 64 stops")
        entry["move"] = False
        entry["values"] = [float(v) for v in values]
    id = add(entry)
    tag(mob, id)
    if values is not None:
        STOPS.append({"object": entry, "tracker": mob, "handle": handle})
    if followers:
        entry["followers"] = []
        for f in followers:
            if any(f is x for x in mob.get_family()):
                raise ValueError("a follower is not in its leader's family")
            fid = add(
                {
                    "label": "",
                    "move": False,
                    "rotate": False,
                    "scale": False,
                    "follows": id,
                }
            )
            tag(f, fid)
            entry["followers"].append(fid)
    return mob


def handle_at(handle) -> list[float]:
    """Where a values object's handle is now."""
    return point(
        handle() if callable(handle) and not isinstance(handle, Mobject) else handle
    )
