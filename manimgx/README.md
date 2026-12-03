# cmv-manimgx

Turn a [ManimGX](https://github.com/academa-labs/manimgx) scene into a CMV film: one file that
Capy plays in the browser without running any Python. You run the exporter on your own
computer, then upload the `.cmv` file.

A film takes one of two forms, and by default the exporter makes both and keeps the smaller:

- **drawn**: what ManimGX's engine was asked to draw (shapes, text, surfaces, colours). It stays
  sharp at any size. It is usually the smaller form for text, formulas, diagrams and graphs.
- **video**: every frame as H.264. It is usually smaller for particles and surfaces that change
  shape every frame.

Under the default `--form auto`, a film with interactive objects, live objects or a marked view
(`interactive_view()`) is exported drawn only, since a video can only play; `--form video` still
makes it a video.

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

## Preview and inspect

Both play the film in Capy's own film player, the same page a Capy user gets: its bar, slides,
sliders, grabbable objects and the fractals it draws. They follow `manimgx preview` and `manimgx
inspect`: what a command writes goes to stdout, one line per file, then its report (`inspect`:
a caption per frame); errors go to stderr; exit 0 on
success, 1 when the scene or film fails, 2 when the command is wrong.

```bash
cmv-manimgx preview scene.py MyScene     # exported, then again on each save
cmv-manimgx preview my-scene.cmv         # a film, read again when it changes
```

`preview` serves a local page on 127.0.0.1 (a free port, or `--port`), prints its address and opens
it in your browser (`--no-open` only prints it). A scene is exported first (`--form`, `--ce` and
`--path` as for `export`; `--form drawn` skips the video form and is quicker), then again each time
the file, or a module beside it that it imports, is saved: the page loads the new film where the
last one was, at the same time and slide. An export's error shows above the last good film. Ctrl+C
stops. Drawn films need a browser with WebGPU, such as Chrome.

```bash
pip install "cmv-manimgx[inspect] @ git+https://github.com/samyung0/cmv-manim#subdirectory=manimgx"
cmv-manimgx inspect my-scene.cmv -t 0,2.5,end --set a=1.5 -o sheet.png
```

`inspect` writes the frames the player shows at those times as storyboard sheets, six to a sheet
(more go on `sheet-2.png`, …; by default `<film>.storyboard.png` beside the film), each captioned
with its time, slide and the sliders set. Without `-t` it takes each slide's end. `--set
name=value` sets a slider (repeat it for more); since a slider only shows at the end of its slide,
a time in a slide with a slider set shows that slide's end. It drives your installed Google Chrome,
headless, through Playwright (the `inspect` extra; no browser is downloaded), and fails with a
message if Chrome or WebGPU is missing: there is no other renderer to fall back on.

The player is built from Capy Notebook (`src/cmv_manimgx/preview/`, with its `NOTICE` naming the
commit) and is released here under this repository's MIT license. Films from the planned ManimGL
exporter will use the same preview: it plays any CMV film.

## Slides, captions and sound

A page plays a film with its own controls, so the film says what they show. The exporter takes
them from the scene, as ManimGX makes them:

- **slides**: the scene's sections (`self.next_section("Title")`), when it has more than one. Capy
  steps through them, stopping at the end of each.  A slide with nothing to narrate can be a single frame: add its objects and wait one frame
  (`self.add(…)`, then `self.wait(1 / config.frame_rate)`). Capy opens it on that frame with
  its sliders, with no fade in.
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

A drawn film's 3D view can always be orbited and zoomed, but `--form auto` keeps the smaller form,
and 3D scenes are often smaller as video, which can't be turned. `interactive_view()` marks the
scene's view as one its viewer is meant to turn: the film is then exported drawn, as a film with
interactive objects is. It is opt-in; an unmarked film's form stays the smaller.

```python
from cmv_manimgx import interactive_view

class Orbit(ThreeDScene):
    def construct(self):
        interactive_view()
        self.set_camera_orientation(phi=60 * DEGREES, theta=-45 * DEGREES)
        self.play(Create(Torus()))
```

## Live objects

`slider(tracker, min, max, label=None, digits=2, name=None)` lets the viewer drag a `ValueTracker`
while the film is paused, and `live(mobject, axes=…, …)` makes a mobject that follows it: Capy
draws it again in the browser at every value. Python can't ship with a film, so a live object
says what it draws as expressions: `+ - * / ^` (or `**`), parentheses, numbers, `pi`, `e`, the
functions `sin cos tan asin acos atan sinh cosh tanh exp ln log sqrt abs floor ceil sign atan2
pow min max` (`log` is base 10), the kind's own variable and the sliders' names.

```python
from cmv_manimgx import live, slider

a = ValueTracker(1)
slider(a, 0.25, 2.5, label="a")      # its name in expressions: the label, or name=…
graph = always_redraw(lambda: axes.plot(lambda x: a.get_value() * np.sin(x)))
live(graph, axes=axes, y="a*sin(x)", x=(-4, 4))
```

| Kind | Call |
| --- | --- |
| a point | `live(dot, axes=axes, at=("1", "a*sin(1)"))` |
| a graph | `live(graph, axes=axes, y="a*sin(x)", x=(-4, 4), samples=600)` |
| a parametric curve | `live(curve, axes=axes, xy=("cos(3*t+a)", "sin(2*t)"), t=(0, TAU))` |
| the area under a graph | `live(area, axes=axes, area="a*sin(x)", x=(-2, 2))` |
| Riemann rectangles | `live(rects, axes=axes, riemann="a*sin(x)", x=(-2, 2), n="floor(4*a)+2", rule="left")` (`left`, `right` or `mid`) |
| an implicit curve F(x, y) = 0 | `live(level, axes=axes, implicit="x^2+y^2-a", x=(-3, 3), y=(-3, 3), grid=(160, 120))` |
| a vector field (`ArrowVectorField`) | `live(field, axes=None, field=("-y", "a*x"), x=(-5.5, 5.5), y=(-2.5, 2.5), arrows=(12, 6))` |
| streamlines (`StreamLines`, `noise_factor=0`) | `live(lines, axes=None, stream=("y", "-a*x"), x=(-3, 3), y=(-2, 2), lines=(4, 3), box=(-4, 4, -3, 3))` |
| a surface z = f(x, y) | `live(surf, axes=axes3d, z="a*sin(x)*cos(y)", x=(-3, 3), y=(-3, 3), colormap=(-1, 1))` |
| a parametric surface | `live(strip, axes=None, xyz=("cos(u)", "sin(u)", "a*v"), u=(0, TAU), v=(-1, 1))` |

- A field, streamlines or a parametric surface without axes is in scene units, as ManimGX's
  fields take scene points. A field's arrows are ManimGX's unless given: `length=` (an
  expression of `r`, the vector's length in scene units; `0.45/(1+exp(-r))`), `tip=`, `width=`;
  Capy draws them all in the first arrow's colour unless a style colours each (a field coloured
  by length gets that style). Streamlines step by Euler as `StreamLines`
  does (`dt=`, `steps=`, by default its `virtual_time / dt + 1`) and stop at `box=`.
- A surface is one colour or `set_fill_by_value` of z (pass its colorscale's range as
  `colormap=`); Capy draws it as a plain mesh on `grid=` (by default the Surface's resolution),
  without its faces' edges. Caps: an implicit grid 200 a side and 20,000 cells, 30×30 arrows,
  60 streamlines of 200 steps, surfaces 100×100.

Styles and numbers (`styles.py` has the details):

| | |
|---|---|
| a style | `live(graph, axes=axes, y="a*x", x=(0, 2), style={"stroke": gradient((BLUE, RED), "a/2"), "stroke_width": "2 + 4*a"})` |
| a style per rectangle or arrow | `live(rects, …, riemann=…, style={"fill": gradient((BLUE, YELLOW), "i/max(n-1, 1)")})` (`i`, `n`, `x`, `y`; a field's also `r`) |
| a style alone | `live(circle, style={"fill_opacity": "a/2", "fill": ("a/2", "0.4", "1 - a/2")})` |
| a number | `live(value, number="a")` (a `DecimalNumber`; `edge=` where its updater keeps it, by default its `edge_to_fix`) |
| a number showing an output | `live(total, number="s", outputs={"s": (area, "area")})` (`"area"`, `"sum"` of a Riemann sum, a point's `"x"` or `"y"`) |

- A style's colours are three expressions (red, green, blue in 0–1) or `gradient(colors, t,
  mix="oklab")`; opacities are 0–1; `stroke_width` is ManimGX's and reads only sliders. Each
  is checked against the scene's paint at the same slider values. A Riemann sum of two colours
  (`color=(A, B)`) and a field coloured by length keep their colours without one.
- A number is drawn again from its characters' outlines, stored at the size the scene shows
  it (0–9, the minus, and the point, comma and plus it may need); it has no unit, ellipsis or
  background rectangle. Caps: 16 gradient stops, 4 outputs, 256 cubics a character, 64 KiB of
  outlines a film.

- A slider and the live objects that use it belong to the section they are declared in: Capy
  shows the slider on that slide, where the film stops.
- The exporter checks each live object against the scene at 5 values across each of its
  sliders' ranges: the scene's drawing must be within 1% of the axes' size of the expression's.
  A lambda and an expression that disagree fail the export, with the object's name.
- The axes must be linear (no log axes) and flat; a film has at most 8 sliders and 64 live
  objects. A live object is one mobject with points (a Riemann sum, a field or streamlines: a
  group).

Files written for ManimGL (`from manimlib import *`, such as 3Blue1Brown's) don't run on ManimGX.

The file format is described in `src/cmv_manimgx/cmv.py`.
