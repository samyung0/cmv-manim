# cmv-manimgl

Turn a scene written for [ManimGL](https://github.com/3b1b/manim) (3Blue1Brown's `manimgl`,
`from manimlib import *`) into a CMV film: one file that Capy plays in the browser without
running any Python. You run the exporter on your own computer, then upload the `.cmv` file.

It runs stock `manimgl==1.7.2` (pinned: the exporter hooks into its internals, which change
between releases) and writes films with [`cmv-manimgx`](../manimgx/), which holds the format,
the writer and the checks. Your scene needs no changes.

A film takes one of two forms, and by default the exporter makes both and keeps the smaller:

- **drawn**: the scene translated, frame by frame, into what ManimGX's player draws (paths,
  text, surfaces, dots, images, the camera). It stays sharp at any size. It is usually the
  smaller form for text, diagrams, graphs and camera moves.
- **video**: ManimGL's own frames, every one as H.264. It is exactly what `manimgl` renders.

## Install

Python 3.13 or newer, and `ffmpeg` on your `PATH` (for the video form):

```bash
pip install "cmv-manimgl @ git+https://github.com/samyung0/cmv-manim#subdirectory=manimgl"
```

(From a checkout, `uv pip install -e manimgl` brings `cmv-manimgx` from `../manimgx`.) ManimGL's
`Tex` and `TexText` need a LaTeX install, as they do in ManimGL itself.

## Use

```bash
cmv-manimgl export scene.py MyScene -o my-scene.cmv
```

- `MyScene` is the Scene class to render; without it, the file's first.
- `--form drawn` or `--form video` keeps one form instead of the smaller.
- `--width`, `--height` and `--fps` set the film's size (default 1280×720 at 30 fps; at most
  1920×1080, either way round, at 60 fps); `--crf` sets the H.264 quality (default 23).
- `--path DIR` adds a folder the scene imports from (3Blue1Brown's `manim_imports_ext`, say).
- `--take FILE` also keeps the drawn form's ManimGX take, which ManimGX's own player can play.

Check a film before uploading it with `cmv-manimgx validate my-scene.cmv`.
See it as Capy plays it with `cmv-manimgx preview my-scene.cmv` (read again whenever you export
again), or as storyboard pictures with `cmv-manimgx inspect my-scene.cmv`.

The summary ends with the kinds of mobject the drawn form left out, if any: pick `--form video`
for such a scene.

## Slides and sound

ManimGL has no sections. The exporter adds ManimGX's `next_section` to ManimGL's `Scene` while
it runs: each call begins a slide at the next frame, and Capy stops at the end of each.

```python
class Lesson(Scene):
    def construct(self):
        self.next_section("A circle")
        self.play(ShowCreation(Circle()))
        self.next_section("A square")
        self.play(ShowCreation(Square()))
```

`self.next_section(name, type="default.normal", notes="")` takes ManimGX's arguments. Plain
`manimgl` does not know it: guard it with `if hasattr(self, "next_section")` to render the same
file both ways.

`self.add_sound("chime.wav")` goes into both forms: a video film carries it as AAC, a drawn film
as ManimGX's player is given it.

## What the drawn form draws

| ManimGL | Drawn as |
| --- | --- |
| VMobject (shapes, `Text`, `Axes`, graphs, `NumberPlane`, …) | its quadratic Béziers raised exactly to ManimGX's cubics; fill and stroke apart, in ManimGL's drawing order (a batch's fills, then its strokes) |
| `Surface`, `ParametricSurface` | a triangle mesh, ManimGL's shading worked out per vertex |
| `DotCloud` | a point cloud |
| `ImageMobject` | a textured mesh |
| `self.frame` (`CameraFrame`) | ManimGL's own projection: centre, size, Euler angles, field of view; `fix_in_frame()` mobjects stay put |

An object that does not change is not sent again, and one that only moves, turns or scales
keeps its shape. `ShowCreation` and `Write` reveal a stroke's shape in a window, and a straight
`Transform` blends its two ends' shapes, so neither sends a new shape every frame.

Not drawn yet (the video form has them all):

- `TexturedSurface`, and mobjects a scene draws with shaders of its own (3Blue1Brown's
  fractals, say): left out. A `GlowDot` is drawn without its glow, and a mobject's
  `set_color_by_code` shader code is not run.
- A colour that varies along one path's points (`set_color_by_gradient` on a single path) is
  drawn as a gradient from its first point to its last, at most 16 colours; a stroke whose width
  varies along it is drawn at its mean width.
- Depth: ManimGL draws a translucent surface's depth, so what comes after it and lies behind
  it is hidden; ManimGX's player shows it through.
- A morph along an arc (`path_arc`) and other non-straight transforms send a new shape each
  frame (correct, but larger).

## Not supported yet

`interactive()` objects, `interactive_view()` and `live()` sliders are cmv-manimgx's (ManimGX
scenes only); they do nothing for a ManimGL scene yet.

## Fidelity

`bench/fidelity.py` exports a scene in both forms and compares the drawn film's frames, drawn by
ManimGX's headless player from the take it holds, with ManimGL's own render of the same frames
(before any H.264), every 10th frame:

```bash
python bench/fidelity.py bench/scenes/text.py TextScene out/ [--png]
```

The scenes in `bench/scenes/` cover text, a graph on axes, fills with opacity, a 3D surface with
the camera orbiting, and 2D camera moves with an image and a fixed title.

## How it hooks into ManimGL

Nothing is forked. While a scene is exported, these are replaced at run time:

- ManimGL's `SceneFileWriter.write_frame`: each frame ManimGL emits is read from its framebuffer
  (video) and translated (drawn);
- ManimGL's `Camera.capture`, skipped when only the drawn form is made;
- ManimGL's `VMobject.pointwise_become_partial` and `Mobject.interpolate`, which also note what a
  part or a morph comes from (the translation reveals or blends those shapes);
- `Scene.next_section`, added;
- ManimGX's `feed.view`, which reads ManimGL's camera, and cmv-manimgx's recorder patches (as
  for a ManimGX scene).

ManimGL reads its resolution from the command line as it is imported, so the exporter imports it
itself, once per process: every export in one process has the first's size.
