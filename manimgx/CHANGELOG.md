# Changelog

## Unreleased

### Fixed

- A live fractal is checked at each slider its window, `c` or coefficients read; it was only
  checked at their first values.

### Changed

- `export.configure()`, `notes()`, `drawn_film()` and `video_chunk()` split out of `export()`
  and `film_video()`, for cmv-manimgl, which feeds ManimGX's `Film` itself.

### Added

- `interactive_view()`: marks a scene's view as one its viewer is meant to turn (orbit and zoom a
  3D view), so `--form auto` keeps the film drawn, as it does a film with interactive objects.
  Opt-in: an unmarked film's form stays the smaller. ManimGX scenes only, as `interactive()`.
- `cmv-manimgx preview scene.py [Scene]` (or `preview film.cmv`): a local page that plays the film
  in Capy's own player (a build of Capy Notebook's, in `preview/`), exported again on each save
  of the scene or a module beside it that it imports, keeping its time and slide; an export's
  error shows above the last good film. `cmv-manimgx inspect film.cmv [-t …] [--set name=value]`:
  the frames that player shows, as storyboard sheets, from headless Google Chrome (the `inspect`
  extra, Playwright).

- `live()` for an implicit curve (`implicit=`), a vector field (`field=`, an
  `ArrowVectorField`), streamlines (`stream=`, `StreamLines`), a surface z = f(x, y) (`z=`) and a
  parametric surface (`xyz=`), on 2D or 3D axes (a 12-number map) or in scene units; each checked
  against the scene at export, a surface's colormap too. `validate()` checks their rules.
- `live(…, style={…})`: a live object's fill and stroke colour (three expressions or
  `gradient(colors, t, mix)`), opacities and stroke width from its sliders, a Riemann sum's and
  a field's per rectangle or arrow; alone, a mobject's style. A two-colour Riemann sum and a
  field coloured by length keep their colours. `live(number_mob, number="…", outputs={…})`: a
  DecimalNumber written again from its characters' outlines, showing an expression of the
  sliders and of other live objects' outputs (an area's or Riemann sum's signed size, a point's
  x or y). Each checked against the scene at export; `validate()` checks the format's addendum 2.
- `validate()` refuses live objects that would evaluate more than 4,000,000 tree nodes a slider
  move, counted as Capy counts them (an implicit curve's fine cells times 5, a Riemann sum's
  1000 rectangles, a style's trees once per element).
- `live(…, lsystem={…})` and `live(…, ifs={…})`: an L-system drawn by a turtle and an IFS's point
  cloud by the chaos game (`designs.LSystem`, `designs.IFS` make the shapes Capy draws); an
  L-system that outgrows 200,000 letters or 20,000 steps is refused, counted without expanding.
  Format addendum 3.
- `live(image, fractal={"kernel": "iterate", …})` and `designs.Fractal("iterate", …)`: a fractal
  from the film's own complex formula (`z0`, `c`, `step`: Burning Ship, Tricorn, Phoenix, Nova…),
  escaping or converging; the format's addendum 5. `validate()` checks its rules.
- `live(image, fractal={…})`: a Mandelbrot or Julia set, Newton's basins or a colour field the
  page draws on the GPU over the image's box; `designs.Fractal` makes the image (numpy, float64)
  and the check compares its pixels at 5 values of each slider. Format addendum 4.

## 0.3.0

### Added

- `slider(tracker, min, max, …)` and `live(mobject, axes=…, …)`: objects a film's viewer
  recomputes by dragging a slider (a point, a graph, a parametric curve, an area, Riemann
  rectangles), declared as expressions, checked against the scene at export. The header's
  `"sliders"`, `"live"` and `"objects"`; `validate()` checks them.

### Fixed

- `validate()` refuses a header nested too deep for JSON, as invalid, rather than failing.

## 0.2.0

### Added

- `interactive(mob, …)`: objects a film's viewer may drag, turn or scale while it is paused,
  bounded by `along`, `within`, `snap`, `step`, `target` and `tolerance`, turned about a `pivot`,
  with `followers` posed with them; and values dragged between stops (`values`, `handle`), each
  stop drawn by the exporter.
- The header's `"slides"` (a film's sections, if it has several) and `"captions"`, in both forms,
  and a video film's `"sound"` (AAC, after its last chunk). `validate()` checks them.

### Fixed

- A film's captions and sound at its end no longer make a chunk without frames.

## 0.1.0

First release: ManimGX scenes (and Manim CE files with `--ce`) exported as CMV films, drawn or
video.
