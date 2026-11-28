"""Objects a film's viewer may hold: move, turn or scale, while the film is paused.

    from cmv_manimgx import interactive
    interactive(triangle, move=True, rotate=True, label="Drag the triangle")

It only tags the mobject (its whole family, as one object); the scene stays plain Manim code and
renders as before without the exporter. The exporter records which records each object draws
(cmv.py: the director's note's "objects", and OWNERS), and Capy's player lets the viewer pose them.
"""

# the objects tagged so far, in order: their ids are 1, 2, …
OBJECTS: list[dict] = []
TAG = "_cmv_object"  # on each member of a tagged family: its object's id


def interactive(
    mob,
    move: bool = True,
    rotate: bool = False,
    scale: bool = False,
    label: str = "",
):
    """Tag `mob` (and its family) as one object its viewer may hold. Returns `mob`."""
    if not isinstance(label, str) or len(label) > 200:
        raise ValueError("an interactive object's label is a string of at most 200 characters")
    if len(OBJECTS) >= 0xFFFF:
        raise ValueError("a film has at most 65535 interactive objects")
    OBJECTS.append(
        {
            "id": len(OBJECTS) + 1,
            "label": label,
            "move": bool(move),
            "rotate": bool(rotate),
            "scale": bool(scale),
        }
    )
    for m in mob.get_family():
        m.__dict__[TAG] = len(OBJECTS)
        m.__dict__.pop("_film_record", None)  # its record is made again, tagged
    return mob
