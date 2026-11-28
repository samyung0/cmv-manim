# cmv-manimgx

Turn a [ManimGX](https://github.com/academa-labs/manimgx) scene into a CMV film: one file that
Capy plays in the browser without running any Python. You run the exporter on your own
computer, then upload the `.cmv` file.

A film takes one of two forms, and by default the exporter makes both and keeps the smaller:

- **drawn**: what ManimGX's engine was asked to draw (shapes, text, surfaces, colours). It stays
  sharp at any size. It is usually the smaller form for text, formulas, diagrams and graphs.
- **video**: every frame as H.264. It is usually smaller for particles and surfaces that change
  shape every frame.

## Install

Python 3.13 or newer (ManimGX needs it), and `ffmpeg` on your `PATH` (for the video form):

```bash
pip install "cmv-manimgx @ git+https://github.com/samyung0/cmv-manim#subdirectory=manimgx"
```

## Use

```bash
cmv-manimgx export scene.py MyScene -o my-scene.cmv
```

- `MyScene` is the Scene class to render; without it, the file's first.
- `--form drawn` or `--form video` keeps one form instead of the smaller.
- `--ce` runs a file written for Manim CE (`from manim import *`) unchanged. ManimGX has Manim
  CE's API, and this resolves the `manim` imports to `manimgx`. Code that uses more of CE than
  ManimGX has still fails.
- `--width`, `--height` and `--fps` set the film's size (default 1280×720 at 30 fps; at most
  1920×1080, either way round, at 60 fps); `--crf` sets the H.264 quality (default 23; lower is
  better and larger).

Check a film before uploading it, with the same structure check the server runs:

```bash
cmv-manimgx validate my-scene.cmv
```

## Slides, captions and sound

A page plays a film with its own controls, so the film says what they show. The exporter takes
them from the scene, as ManimGX makes them:

- **slides**: the scene's sections (`self.next_section("Title")`), when it has more than one. Capy
  steps through them, stopping at the end of each.
- **captions**: `self.add_subcaption("Text", duration=2)`.
- **sound**: `self.add_sound("chime.wav")` (and ManimGX's speech). A video film carries it as
  AAC; a drawn film, as ManimGX's player is given it.

```python
class Lesson(Scene):
    def construct(self):
        self.next_section("A circle")
        self.add_subcaption("First, a circle.", duration=2)
        self.add_sound("chime.wav")
        self.play(Create(Circle()))
        self.next_section("A square")
        self.add_subcaption("Then a square.", duration=2)
        self.play(Create(Square()))
```

In the file they are the header's `"slides"` and `"captions"`, each a list of `[start, end,
text]` rows in seconds, and a video film's `"sound"`: `{"offset", "bytes", "type": "audio/aac"}`,
its soundtrack after its last chunk (`src/cmv_manimgx/cmv.py` has the details).

## Interactive objects

`interactive(mobject, …)` lets the film's viewer hold an object while the film is paused: drag
it, turn it or scale it. It only tags the mobject (with its whole family, as one object): the
scene stays plain Manim code and renders as before without the exporter. A film with interactive
objects is exported drawn, unless `--form video` is asked for (a video's objects only play).

```python
from cmv_manimgx import interactive

class Target(Scene):
    def construct(self):
        ring = Circle(radius=0.3, color=GREEN).shift(RIGHT * 2)
        dot = Dot(LEFT * 3, color=YELLOW)
        interactive(dot, target=ring, tolerance=0.25, label="Put the dot in the ring")
        self.play(Create(ring), FadeIn(dot))
```

`interactive(mob, move=True, rotate=False, scale=False, label="", *, …)`, in scene units:

| Keyword | What it does |
| --- | --- |
| `move`, `rotate`, `scale` | What the viewer may do to it: drag, turn, scale (by default, drag only). |
| `label` | What the page calls it (at most 200 characters), e.g. "Drag the dot". |
| `along=curve` | It moves only along this VMobject (sampled as a polyline). |
| `within=axes` | It stays within a rectangle: a mobject's box, or `(x0, y0, x1, y1)`. |
| `snap=1` | Its moves snap to a grid of this step. |
| `step=15` | Its turns snap to steps of this many degrees. |
| `pivot=point` | It turns and scales about this point, not its centre. |
| `followers=[mob, …]` | These take its pose rigidly (grabbing one grabs it); they must not be in its family. |
| `target=ring, tolerance=0.25` | Where the viewer should put it (a point, or a mobject's centre) and how near counts. One needs the other. |
| `values=[1, 2, 3], handle=…` | A value dragged between stops: `mob` is a `ValueTracker`, and the exporter draws the section's last frame again for each value (the tracker set to it, the updaters run). `handle` is where the viewer grabs it at each stop: a point, a mobject (its centre) or a function returning a point. Not with `move`, `rotate` or `scale`. |

```python
width = ValueTracker(2)
box = always_redraw(lambda: Rectangle(width=width.get_value(), height=1))
interactive(width, values=[1, 2, 3, 4], handle=lambda: box.get_right(), label="Drag the edge")
```

Files written for ManimGL (`from manimlib import *`, such as 3Blue1Brown's) don't run on ManimGX.

The file format is described in `src/cmv_manimgx/cmv.py`.
