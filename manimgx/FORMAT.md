# Live film objects: the shared format (v1, 2026-11-29)

Three parts implement this at once and must agree exactly: the ManimGX fork (engine
calls), the exporter (`slider()`, `live()`), and Capy (TS evaluator and builders, Go
check). Background and measurements: Capy's research report on recomputing scenes live
(2026-11-29, sections 3–4), summarised in Capy's `openwiki/films.md`, "Live objects".

v1 covers rungs 1–3: a point, a graph y = f(x), a parametric curve, an area under a
graph, Riemann rectangles. 2D only (z = 0). Surfaces, fields, implicit curves,
designs and fractals come later and must fit in without changing what is here.

## Header fields (CMV header JSON, next to `slides`, `captions`, `objects`)

```json
"sliders": [
  {"name": "a", "label": "a", "min": 0.25, "max": 2.5, "value": 1.0, "digits": 2, "section": 1}
],
"live": [
  {"object": 3, "part": 0, "kind": "graph", "map": [1.25, 0, 0, 0, 0.9167, 0],
   "x": [-4, 4], "samples": 600, "y": ["*", "a", ["sin", "x"]]},
  {"object": 4, "part": 0, "kind": "point", "map": [...], "at": [1, ["*", "a", ["sin", 1]]]},
  {"object": 5, "part": 0, "kind": "curve", "map": [...], "t": [0, 6.2832], "samples": 600,
   "xy": [["cos", ["+", ["*", 3, "t"], "a"]], ["sin", ["*", 2, "t"]]]},
  {"object": 6, "part": 0, "kind": "area", "map": [...], "x": [-2, 2], "samples": 400,
   "y": ["*", "a", ["sin", "x"]]},
  {"object": 7, "part": 0, "kind": "riemann", "map": [...], "x": [-2, 2],
   "n": ["+", ["floor", ["*", 4, "a"]], 2], "rule": "left", "y": ["*", "a", ["sin", "x"]]}
]
```

### `sliders`
- `name`: the variable name used in trees. Matches `^[a-z][a-z0-9_]{0,15}$`, and is not a
  reserved name (`x`, `y`, `t`, `pi`, `e`, or any function name).
- `label`: shown to the viewer (≤ 40 chars).
- `min` < `max`, both finite; `value` in [min, max] is the slider's value in the film's
  own frame where the film stops for that slider (its section's last frame). The film's
  held drawing of every live object is that object at `value`.
- `digits`: 0–6, how many decimals the value shows with.
- `section` (optional): the slide index (0-based, into `slides`) the slider belongs to;
  Capy shows it only on that slide. Absent: shown on every slide.
- At most 8 sliders; names unique.

### `live`
- `object`: an object id the film tags (the exporter's `interactive`/OWNERS ids; it must be
  in the film's objects). `part`: which of that object's records (0-based), default 0.
  One (object, part) at most once.
- `hide` (optional): other parts of the same object Capy hides while the live path
  shows (`liveHide`), e.g. a Riemann group's other rectangles, which the live path
  replaces with all of its own: unique integers, ≠ `part`, at most 1000.
- The header's `objects` (written by the exporter: `[{"id", "label", "move", "rotate",
  "scale", ...}]`) lists the film's tagged objects; every `live.object` must be one of
  their ids.
- `map`: the axes' affine map from math coordinates to scene units, 2D:
  `[ax, bx, cx, ay, by, cy]` meaning `X = ax*x + bx*y + cx`, `Y = ay*x + by*y + cy`, `Z = 0`.
  The exporter takes it from `axes.c2p` at (0,0), (1,0), (0,1). Non-linear axes are refused.
- Kinds and their fields (all ranges are plain numbers, lo < hi, finite):
  - `point`: `at` = [xTree, yTree]. Capy moves the object by the difference between its
    place at the slider's value and at `value` (the engine's existing `pose`), so its
    shape and paint stay the film's.
  - `graph`: `y` tree in `x`; `x` range; `samples` (2–10000). Capy draws the curve
    (asymptote breaks allowed: a non-finite sample breaks the path into subpaths).
  - `curve`: `xy` = [xTree, yTree] in `t`; `t` range; `samples` (2–10000).
  - `area`: the region between y = f(x) and y = 0 over the `x` range; `y` tree; `samples`
    (2–10000). One closed subpath per run of finite samples.
  - `riemann`: `n` tree (sliders only, no x), evaluated, floored, clamped to 1–1000;
    `rule` ∈ `left`, `right`, `mid`; `y` tree; `x` range. One closed rectangle subpath each.
- Variables a tree may use: its kind's own (`x` for graph/area/riemann `y`; `t` for curve;
  none for point `at` and riemann `n`) and the declared slider names. Constants `pi`, `e`.
- At most 64 live objects.

## Trees

A tree is a JSON number (finite), a name (string), or an array `[op, ...args]`:
- `+` `*` with 2 or more args; `-` `/` `^` with exactly 2; `neg` with 1.
- Functions (exactly these, Capy's graph `CALLS` set): 1 arg: `sin cos tan asin acos atan
  sinh cosh tanh exp ln log sqrt abs floor ceil sign`; 2 args: `atan2 pow min max`.
  `log` is base 10, `ln` natural.
- Caps: ≤ 512 nodes per tree (every array, number and name is a node), depth ≤ 32 (a
  leaf is depth 1); the compact JSON of `sliders` plus `live`
  ≤ 32 KiB (the header itself is capped at 64 KiB).
- Evaluation is IEEE double; a non-finite result is "no value" (a graph breaks there, an
  area run ends, a point stays where it was, a Riemann rectangle of height 0).

## Who checks what
- The exporter refuses anything above at export (with the object's name) and checks each
  live object against the Python scene at 5 slider values across the range: the
  mobject's points vs the tree's samples through `map`, within 1% of the axes' size.
- The server (`server/internal/cmvfile`) refuses a film whose `sliders`/`live` break any
  rule here, as `*Invalid`. Capy's reader checks the same and treats a broken film as
  failed. Shared vectors: `server/internal/cmvfile/testdata/live-vectors.json`, an
  array of `{"name", "ok": bool, "sliders": [...], "live": [...]}` both Go and TS tests
  read (objects for the vectors: ids 1–9 exist).

## Engine calls (fork, web player)

```ts
/** Replaces part `part` of tagged object `id` with cubic Béziers in scene units:
 * `points` is x,y,z of 4 control points per cubic; `subpaths` is [first, end, closed, 0]
 * per subpath (cubic indices). Keeps the record's paint and draw order. Until reset(). */
livePath(id: number, part: number, points: Float64Array, subpaths: Uint32Array): number;
/** Hides or shows part `part` of object `id` (a part the live object doesn't use). */
liveHide(id: number, part: number, hidden: boolean): void;
```
`reset()` drops live paths with the poses; `pick`, `bounds`, `toCanvas`-based handles see
the live geometry. `liveMesh` (prototype) stays for surfaces later.

# Addendum: rungs 4 and 5 (2026-11-30, additive)

Six kinds join v1: an implicit curve, a vector field, streamlines, a surface z = f(x, y) and
a parametric surface. Every v1 film stays valid and reads the same; nothing above changes.
The caps below marked *(pending)* are defaults awaiting Epo's sign-off.

## The 3D map
Surfaces carry a 12-number `map`, the axes' affine map from math to scene units:
`[ax, bx, cx, dx, ay, by, cy, dy, az, bz, cz, dz]` meaning `X = ax*x + bx*y + cx*z + dx`,
`Y = ay*x + … + dy`, `Z = az*x + … + dz`. The exporter takes it from `ThreeDAxes.c2p` at the
origin and the three unit points (non-linear axes refused). Every other kind keeps the
6-number 2D map.

## Own variables
A tree may use its kind's own variables and the sliders: `x`, `y` for `implicit` `f`,
`field`/`stream` `uv` and `surface` `z`; `r` for `field` `length`; `u`, `v` for
`surface_uv` `xyz`. A slider may not be named as one of its object's own variables (`r`,
`u`, `v` aren't reserved for every film, so this is checked per object).

## Grids
A grid is `[nx, ny]`, two whole numbers. Start points (`field` `arrows`, `stream` `lines`)
include both ends of their range: the k-th of n is `lo + k * (hi - lo) / (n - 1)`, and
n = 1 is `lo`. Cell counts (`implicit`, surfaces) divide the range into equal cells.

## Kinds
- `implicit`: `f` tree in x, y; `x`, `y` ranges; `grid` fine cells, each 2–200 and
  nx·ny ≤ 20,000 *(pending: about the report's 0.05 step on an 8×6 box)*. Drawn: the curve
  F(x, y) = 0 by Capy's marching squares (`graph/curves.ts` `traceRuns`, the graph rows'
  `equationRuns` rules: corners on a coarse grid of 2×2 fine cells, cells the curve may
  cross split, each crossed edge closed in by 4 halvings, a pole's edge left out), each
  run of points smoothed as a graph's; a run that ends on its first point is a loop.
- `field`: `uv` = [u tree, v tree] in x, y, the vector at math point (x, y); `x`, `y`
  ranges; `arrows` = [nx, ny], each 1–30 *(pending)*; `length` tree in r (the vector's
  length in scene units) and the sliders; `tip` and `width` (scene units, positive, ≤ 10).
  Each arrow: tail P = map(x, y); w = A·(u, v) with A the map's linear part; r = |w|; no
  arrow where w isn't finite, r = 0, or L = length(r) isn't finite or ≤ 0. With d = w / r,
  T = min(tip, L / 4) and W = min(width, L / 20) (ManimGX's `Arrow`: tip at most a quarter
  of the length, as wide as long; stroke at most 5 hundredths per unit of length): a shaft
  W wide from P to P + (L − T)·d and a tip T wide at its base there, its point at P + L·d.
  One closed outline of 7 straight cubics per arrow, drawn in its record's paint (the
  exporter names the first arrow's tip, a filled record). An arrow with a corner past FAR
  (100 scene units) is left out.
- `stream`: `uv` trees in x, y; `x`, `y` ranges and `lines` = [nx, ny] (each 1–60,
  nx·ny ≤ 60 *(pending)*): where the lines start; `dt` (positive, finite); `steps` (1–200
  *(pending)*); `box` = [x0, x1, y0, y1] (x0 < x1, y0 < y1). Each line: p₀ its start,
  p₍ₖ₊₁₎ = pₖ + dt·F(pₖ) (Euler, as ManimGX's `StreamLines`), at most `steps` steps, ending
  before the first point outside the box or not finite; drawn through the map, smoothed as
  a graph's, a run ending past FAR. A line of fewer than 2 points draws nothing.
- `surface`: `z` tree in x, y; `x`, `y` ranges; `grid` cells, each 1–100 *(pending, the
  report's 100×100 ceiling for JS)*; optional `colormap` = [lo, hi] (a range); a 3D `map`.
- `surface_uv`: `xyz` = [x, y, z trees] in u, v; `u`, `v` ranges; `grid`; optional
  `colormap`; a 3D `map`.

Both surfaces are a plain mesh (`liveMesh`), not ManimGX's spline-refined faces:
(nx + 1)(ny + 1) vertices, vertex (i, j) at index i·(ny + 1) + j (i along x or u), at
(x_i, y_j, f) or the `xyz` value; two triangles per cell, [a, b, c] and [a, c, d] with
a = (i, j), b = (i + 1, j), c = (i + 1, j + 1), d = (i, j + 1) (ManimGX's `grid_triangles`);
normals the unit cross product of the scene-space differences along i and along j (central
inside, one-sided at the edges; (0, 0, 1) where it has no length); uvs, with a `colormap`,
u = (0.5 + 255·clamp((z − lo) / (hi − lo), 0, 1)) / 256 and v = 0.5, z the math height
(ManimGX's `set_fill_by_value`, whose 256-texel colormap the record carries), else 0. A
cell with a corner not finite or past FAR is left out (its triangles dropped). No outline
is drawn (ManimGX's face edges go while the surface is live). The exporter refuses a live
surface painted per face (a checkerboard): its colors are one fill or `set_fill_by_value`'s
of z.

## Engine call
```ts
/** Replaces part `part` of tagged object `id` with a mesh in scene units: f32 points
 * (x, y, z), normals and uvs (u, v) per vertex; `triangles` indexes them (empty: the same
 * triangles as last time, the vertices rewritten in place); `outline`, `block` as a
 * recorded mesh's (0, 0: none); `rows` RGBA per vertex (empty: the record's own). Keeps
 * the record's paint, texture, light and draw order. Until reset(). Its triangles. */
liveMesh(id, part, points, normals, uvs, triangles, outline, block, rows): number;
```

## The exporter's check, per kind (5 values of each slider, within 1% of the axes' size)
- `implicit`: F = 0's crossings of the grid's edges (a pole's edge left out) against the
  scene's curve, both ways, what shows in the frame.
- `field`: the arrows' tails and points (`Arrow.get_start`, `get_end`) against the
  expression's, both ways as point sets.
- `stream`: each line against the expression's from the same start (starts in x-then-y
  order, as `StreamLines` makes them), both ways, what shows.
- `surface`: each scene sample's height against f at its (x, y) (through the inverse map),
  and the two meshes' boxes; `surface_uv`: the expression at the Surface's own (u, v) grid,
  and the boxes. With a `colormap`, the Surface's uvs must be `set_fill_by_value`'s over it.
- Without `axes=` a field, streamlines or parametric surface is in scene units (identity map;
  ManimGX's fields take scene points), the tolerance 1% of the frame.

# Addendum 2: styles, numbers, picking through (2026-11-30, additive)

Every v1 and addendum film stays valid and reads the same. Caps marked *(pending)* await
Epo's sign-off.

## `style` (optional, on any live object)
```json
"style": {"fill": Color, "fill_opacity": Tree, "stroke": Color, "stroke_opacity": Tree,
          "stroke_width": Tree}
```
- Any subset of the five keys; a key absent keeps the record's own. Other keys are let be.
- `Color` is `[rTree, gTree, bTree]` (0–1, clamped) or a gradient
  `{"stops": [[r, g, b], …], "t": Tree, "mix": "oklab" | "srgb"}`: 2–16 *(pending)* stops of
  numbers in 0–1, evenly spaced; t clamped to 0–1; position p = t·(k − 1), between stops
  ⌊p⌋ (at most k − 2) and the next. `oklab` mixes as ManimGX's `mix_rgba`/`color_gradient`
  (sRGB → linear → LMS → cube root → Lab, its matrices; back clipped in linear), `srgb` as
  its fields' `pos_to_rgb` (a plain lerp).
- Opacities clamp to 0–1; `stroke_width` is ManimGX's (hundredths of a scene unit), at
  least 0. A tree with no value (not finite) keeps the record's own for that key.
- Trees read the sliders, and for `riemann` and `field` the element variables:
  - `riemann`: `i` (0-based rectangle), `n` (rectangles drawn), `x` (its sample), `y`
    (f there, math units).
  - `field`: `i` (among the arrows drawn), `n` (arrows drawn), `x`, `y` (its start, math
    units), `r` (its vector's length, as `length` reads it).
  `stroke_width` reads only the sliders. A key whose trees read an element variable is
  per element (each rectangle or arrow, a subpath of the live path); the others are one
  value for the part.
- A slider may not be named `i` or `n` where a `riemann` or `field` object has a `style`
  (a slider named so beside an unstyled one stays valid).
- A surface with a `colormap` refuses `fill` and `stroke` (its colours are the colormap's).

## `kind: "style"`
`{"object", "part", "kind": "style", "style": {…}}`: no `map`, no geometry: the part's style
alone (sliders only).

## `kind: "number"`
```json
{"object": 9, "part": 0, "hide": [1, 2, 3], "kind": "number", "value": Tree,
 "from": {"s": {"object": 6, "part": 0, "output": "area"}},
 "digits": 2, "sign": false, "commas": true, "gap": 0.04,
 "anchor": [5.76, 1.0], "edge": [-1, 0],
 "glyphs": {"0": {"box": [w, h], "points": [x, y, …], "subpaths": [first, end, closed, …]}, …}}
```
- No `map`; scene units. `value` reads the sliders and the `from` names.
- `from` (optional, ≤ 4 *(pending)*): name → another live object's output, `object` and
  `part` (default 0) naming a live entry of this film other than itself: `area` (an
  `area`'s signed size: trapezoids over its samples, each pair of finite ones, math units),
  `sum` (a `riemann`'s: each rectangle's width times its finite f), `x`, `y` (a `point`'s
  `at` values). Names follow slider-name rules and differ from the sliders.
- `digits` 0–6, `sign`, `commas` (required booleans): the text is Python's
  `format(v, "[+]z[,].{digits}f")` of the exact double, half to even; none past 24 chars or
  |v| ≥ 1e15 or not finite (the page keeps what it drew).
- `glyphs`: the characters it may draw, from `0123456789.-,+`; required: 0–9 and `-`, `.`
  if digits > 0, `,` if commas, `+` if sign. Each: `box` [width, height] (ManimGX's
  `boundary_box`, 0–10 units), `points` x, y of 4 control points per cubic from the box's
  lower left (1–256 cubics *(pending)*, |v| ≤ 10), `subpaths` triples [first, end, closed]
  (1–64 *(pending)*, first < end ≤ cubics, closed 0/1).
- Layout (DecimalNumber's `_lay_out` and `set_value`): character k's box starts `gap` after
  k − 1's ends, bottoms at 0; a `-` followed by a character has its top at that character's
  middle (bottom = next.height / 2 − height); a `,` sits half its height down. The boxes'
  union's point at `edge` (each −1 low, 0 middle, 1 high) moves to `anchor`. All glyphs go
  into one live path on `part`; `hide` hides the number's other records.
- Size: `sliders` + `live` with every `glyphs` left out stay ≤ 32 KiB; all `glyphs`
  together ≤ 64 KiB *(pending)*.

## Engine calls (fork, web player; `0.1.1-capy.6`)
```ts
/** Every tagged object at (x, y) canvas pixels, topmost first (each as pick() finds it). */
pickAll(x: number, y: number): Uint32Array;
/** Restyle part `part`: fill RGBA, stroke RGBA, stroke width in scene units (9 values),
 * each NaN the record's own; a paint given any value is one colour (its rows let go).
 * Empty: its own style again. Until reset(). */
liveStyle(id: number, part: number, values: Float32Array): void;
/** Colour a live path's subpaths: RGBA rows per subpath in order (NaN: the part's own,
 * after liveStyle; subpaths past the rows take the part's). Each subpath draws as a record
 * of its own (a path per subpath, rebuilt only when livePath changes); new rows never
 * rebuild the path. Empty rows: one paint again. Until reset(). */
liveColors(id: number, part: number, fill: Float32Array, stroke: Float32Array): void;
```
Overrides are applied to the record before paint, so the Paper theme turns them as it turns
the film's colours. `pick`, `bounds` and `pickAll` see restyled widths and the pieces.

## Capy
- A press takes the topmost holdable object of `pickAll`: an object tagged only to be drawn
  live is part of the picture, so the press goes through it. Draw order stays the film's.
- A style's uniform keys go to `liveStyle`; per-element keys to `liveColors` rows from the
  elements the path last drew. A slider only a style reads never rebuilds the path.

## The exporter's check
- Styles: at the same 5 values per slider, the part's paint (fill and stroke RGBA, stroke
  width) against the uniform keys, and each rectangle's or arrow tip's against the
  per-element keys, within 0.01 (a width within 1%).
- Defaults: a Riemann sum whose rectangles differ in colour and whose style sets no fill gets
  `fill` = an OKLab gradient of its first and last rectangles' colours at
  t = 1 − (n − 1 − i) / max(n − 1, 1) (`color_gradient`'s, one rectangle the last colour); a
  field coloured by length (`single_color` False) gets an sRGB gradient of its `rgbs` at
  t = (r − lo) / (hi − lo) over its colour range. Where the scene disagrees with that
  default at a checked value (a sum with `show_signed_area`'s inverted rectangles, three or
  more colours) the exporter drops it, says so, and the part keeps one paint as before; other
  gradients are passed as `style=`.
- Numbers: each character's outline against its glyph laid out for the expression's value
  (within 1% of a glyph's height), or for the value one in its last place either way (a
  rounding edge); `outputs` computed as Capy computes them. A DecimalNumber with a unit,
  ellipsis or background rectangle, or a complex value, is refused.

# Addendum 3: designs (2026-12-01, additive)

Two kinds join: an L-system drawn by a turtle and an IFS's point cloud by the chaos game.
Every earlier film stays valid and reads the same. Caps marked *(pending)* await Epo's
sign-off. Both carry the 6-number 2D `map` (the axes', or the identity in scene units) and may
carry a `style` (sliders only: no element variables).

## `kind: "lsystem"`
```json
{"object": 1, "part": 0, "kind": "lsystem", "map": [1, 0, 0, 0, 1, 0],
 "axiom": "F", "rules": {"F": "FF-[-F+F+F]+[+F-F-F]"}, "depth": ["floor", "n"], "max_depth": 4,
 "angle": "a", "step": ["/", 5.5, ["^", 2, ["+", "d", 1.5]]], "start": [0.8, -3.6], "heading": 90}
```
- `axiom` (1–64 *(pending)*) and each rule's body (0–64) are letters `A–Z a–z` and the
  turtle's `+ - [ ] |`, their brackets closed in order (no `]` before its `[`). `rules`: up to
  16 *(pending)*, each keyed by one letter; a letter without a rule stays itself.
- `depth`: a tree in the sliders, floored and kept to 0–`max_depth`; not finite: no value (the
  page keeps what it drew). `max_depth`: a whole number 0–12 *(pending)*.
- Growth: at every depth k ≤ `max_depth` the string is at most 200,000 letters and draws at
  most 20,000 steps (F and G) *(pending)*. Checked without expanding: c₀ counts the axiom's
  letters; c₍ₖ₊₁₎[b] = Σₐ cₖ[a] · (the count of b in a's body, a itself if it has no rule);
  the length is Σ cₖ, the steps cₖ[F] + cₖ[G]. Counts stop at 10¹⁵ (past every cap, exact in a
  double).
- `angle` (degrees), `step` (the design's units), `heading` (degrees, 0 along +x,
  counterclockwise) and `start` [x, y]: trees in the sliders and `d`, the depth drawn. A
  slider may not be named `d` on an L-system.
- The turtle walks the string at depth d from `start` heading `heading`: `F`, `G` step
  forward drawing, `f`, `g` without; `+` turns by `angle`, `-` by −`angle`, `|` by 180; `[`
  keeps its place and heading, `]` takes the last kept back. A step goes from (x, y) to
  (x + step·cos(θ·π/180), y + step·sin(θ·π/180)), θ the heading so far (the sum of its turns).
  Every step drawn is one straight cubic through `map`; a run of steps without a move or a
  `]` between them is one open subpath; a step with an end past FAR (100 scene units) is left
  out (its run breaks there). A turtle number not finite: an empty path.

## `kind: "ifs"`
```json
{"object": 2, "part": 0, "kind": "ifs", "map": [0.65, 0, 0, 0, 0.65, -3.4],
 "maps": [[0, 0, 0, 0.16, 0, 0], [0.85, "b", ["neg", "b"], 0.85, 0, 1.6], …],
 "weights": [1, 85, 7, 7], "points": 30000, "skip": 20, "seed": 1}
```
- `maps`: 1–8 *(pending)*, each six trees [a, b, c, d, e, f] in the sliders: (x, y) →
  (a·x + b·y + e, c·x + d·y + f), computed as written, left to right.
- `weights`: one tree per map, in the sliders; a value not finite or below 0 counts as 0. All
  0: no value.
- `points` 1–100,000 *(pending)*, `skip` 0–1000, `seed` a whole number 0–2³²−1.
- The chaos game: (x, y) = (0, 0); for each of `skip` + `points` iterations, u is mulberry32's
  next number from `seed` (JavaScript's: `a = a + 0x6D2B79F5 | 0; t = imul(a ^ a >>> 15, a | 1);
  t = t + imul(t ^ t >>> 7, t | 61) ^ t; u = ((t ^ t >>> 14) >>> 0) / 2³²`), the map is the
  first k with u < (w₀ + … + wₖ) / W (the running sum divided by the total; the last of
  weight above 0 if none), and (x, y) becomes its image. Iterations from `skip` on are kept,
  through `map`; one not finite or past FAR is left out.
- Drawn as the cloud's record (a PMobject: one colour, its point size) with `livePoints`.

## Per-move budget
One slider move evaluates at most 4,000,000 tree nodes over every live object (Epo 2026-12-01),
counted at worst (Capy's `liveWork`, the exporter's `live_work`). An L-system counts its trees
once plus the longest string's letters and the most steps drawn at any depth up to
`max_depth`; an IFS its trees once plus 4 a chaos-game iteration (`skip` + `points`)
*(pending, these two costs)*.

## Engine call (fork, web player; `0.1.1-capy.8`)
```ts
/** Replaces part `part` of tagged object `id`, a point cloud, with points in scene units:
 * f32 x, y, z each. Keeps the record's paint, point size and draw order; written in place
 * while the count is the same. Empty: draws nothing. Until reset(). Its points. */
livePoints(id: number, part: number, points: Float32Array): number;
```
An L-system draws with `livePath`.

## The exporter's check
- `lsystem=` takes the axiom, rules and expressions (`depth` of the sliders, the others of the
  sliders and d); `max_depth` defaults to the deepest the depth gives over its sliders'
  ranges (9 values each, every combination). A design that outgrows the caps is refused at
  `live()`. At 5 values of each slider, the scene's lines against the turtle's, both ways
  (what shows), within 1% of the axes' size.
- `ifs=` takes the maps, weights, points, skip and seed (20000, 20 and 1 unless given). The
  scene's cloud is one PMobject of one colour; at 5 values of each slider at least 99%
  *(pending)* of its points are within 1% of the axes' size of the chaos game's, and of those
  of theirs. `designs.LSystem` and `designs.IFS` make the very shapes Capy draws.

# Addendum 4: fractals (2026-12-01, additive)

One kind joins: a picture computed per pixel from a preset kernel, drawn by the page on the GPU
over the film's region. Every earlier film stays valid and reads the same. Caps marked
*(pending)* await Epo's sign-off. A fractal has no `map` and no `style`.

## `kind: "fractal"`
```json
{"object": 3, "part": 0, "kind": "fractal", "kernel": "julia",
 "box": [-3.2, 3.2, -1.8, 1.8], "window": [-1.6, 1.6, -0.9, 0.9],
 "iterations": 300, "power": 2, "c": ["a", "b"], "cycle": 24,
 "colors": [[0.05, 0.05, 0.2], [0.2, 0.5, 0.9], [1, 0.9, 0.5]], "inside": [0, 0, 0]}
```
- `kernel`: `mandelbrot`, `julia`, `newton` or `field`.
- `box` [x0, x1, y0, y1]: where the picture is, in scene units (its image's box in a 2D scene):
  numbers, x0 < x1, y0 < y1, each within FAR (100).
- `window` [re0, re1, im0, im1]: four trees in the sliders, the plane at the box's left, right,
  bottom and top edges. Of a picture w × h pixels, pixel (i, j), i from the left and j from the
  top, is p = (re0 + (i + ½)(re1 − re0)/w, im1 − (j + ½)(im1 − im0)/h). One not finite: no value
  (the page keeps what it drew).
- `colors`: 2–16 *(pending)* sRGB [r, g, b] in 0–1, mixed in sRGB; `inside` one more.
  Cyclic colours (the escape and Newton kernels) at t in [0, 1): s = t·k for k colours, the mix of
  colour ⌊s⌋ and the next (the last's next is the first) at s − ⌊s⌋. Linear colours (`field`) at t
  in [0, 1]: s = t·(k − 1), the mix of colour ⌊s⌋ and the next (t = 1 is the last).
- `mandelbrot`, `julia`: `iterations` 1–2000 *(pending)*, `power` a whole number 2–8, `cycle`
  above 0 and at most 2000 (the iterations one sweep through the colours takes). `julia` has `c`,
  two trees in the sliders (re, im); one not finite: no value. z = 0 and c = p (mandelbrot), or
  z = p (julia); for n = 0, 1, …, `iterations` − 1: if |z|² > 256 it escaped at n, else
  z ← z^power + c (complex). Escaped: ν = n + 1 − ln(ln|z| / ln 16) / ln(power), the cyclic colour
  at t = ν/`cycle` − ⌊ν/`cycle`⌋. Never escaped: `inside`.
- `newton`: `iterations` 1–2000, `coefficients` 3–9 pairs of trees in the sliders [re, im], the
  polynomial's from the highest power down (degree 2–8); one not finite: no value. z = p; for
  each iteration: q = the polynomial at z and q′ its derivative (Horner); q′ = 0: it stops; the step
  s = q/q′, z ← z − s; |s|² < 10⁻¹⁰: converged. Converged: the cyclic colour at
  t = atan2(Im z, Re z)/2π − ⌊atan2(Im z, Re z)/2π⌋ (a root's angle). Else `inside`.
- `field`: `f` a tree in x, y (p's coordinates) and the sliders, `range` [lo, hi] numbers,
  lo < hi. The linear colour at t = (f − lo)/(hi − lo) kept to [0, 1]; f not finite: `inside`.

## How the page draws it
Capy generates the kernel's WGSL itself (authors never ship shaders: a field's tree becomes a
WGSL expression in f32, the other kernels' trees are evaluated once a move and sent as numbers)
and draws it on a WebGPU canvas laid over the box (its corners through `toCanvas`), opaque, in
the film canvas's pixels (never more than the film's own). It covers whatever the film draws
over the box. While a slider moves, an iterating kernel takes at most 100 iterations
*(pending)*; 150 ms after the last move, its full count. Until `reset()`. In a 3D view, or with
no WebGPU (or its device lost), the film's own frame stays. Per move, a fractal's trees count once
toward the 4,000,000 nodes *(pending)*; a field's `f` runs per pixel on the GPU and counts once.

## The exporter's check
`fractal=` takes the kernel and its expressions (`window`, and `c`, `coefficients` or `f`), its
`iterations` (300), `power` (2), `cycle` (32), `range`, `colors` and `inside`; the scene's mobject is one
ImageMobject, its box the image's. `designs.Fractal(...)` makes that image (the very picture Capy
draws, computed in float64 by numpy). At 5 values of each slider, the scene's image against the
kernel's picture at the image's own pixels: at least 99% *(pending)* of the pixels within 2/255
of each channel, and the image's box within 1% of the frame's size.

# Addendum 5: iterate fractals (2026-12-03, additive)

A fractal's fifth kernel: the film's own complex formula. Every earlier film stays valid and
reads the same. Decided by Epo 2026-12-03: whole-number powers only, `w`, 64 nodes a tree,
plain counts without a `degree`; caps marked *(pending)* await his sign-off.

## `kernel: "iterate"`
```json
{"object": 4, "part": 0, "kind": "fractal", "kernel": "iterate",
 "box": [-4, 4, -2.25, 2.25], "window": [-2.5, 1.5, -1.3, 0.6],
 "z0": 0, "c": "p",
 "step": ["+", ["^", ["+", ["abs", ["re", "z"]], ["*", "i", ["abs", ["im", "z"]]]], "n"], "c"],
 "stop": {"escape": 16}, "degree": "n",
 "iterations": 300, "cycle": 32, "colors": [[0, 0, 0.3], [1, 0.8, 0]], "inside": [0, 0, 0]}
```
(Burning Ship with a power slider `n`.) `box`, `window`, `colors`, `inside`, `iterations` and
`cycle` are as addendum 4's escape kernels; the window's trees stay real.

- **Complex trees** `z0`, `c` and `step`: the tree shape above, but every value is complex. At
  most 64 nodes each.
  - Names: `p` (the pixel's point), `i`, `pi`, `e` and the sliders (real, read as x + 0i); `step`
    also `z`, `c` and `w` (the previous z).
  - Ops: `+`, `*` (two or more), `-`, `/`, `neg`; `re`, `im`, `conj`, `abs` (the modulus), each a
    complex number with no imaginary part but `conj`; `exp`, `sin`, `cos`, `sinh`, `cosh`; `^`,
    whose exponent is a whole number 0–16 or a slider whose range lies in 0–16 (rounded half to
    even), computed by squaring and multiplying.
  - Not allowed: `ln`, `sqrt`, `arg` and real powers, whose branch cuts land differently in f32
    and float64.
  - A slider may not be named `z`, `c`, `p`, `w`, `i`, `re`, `im` or `conj` in a film with an
    iterate fractal's object.
- **The loop:** z = `z0`(p), c = `c`(p), w = 0; for n = 0, 1, …, `iterations` − 1, by `stop`:
  - `{"escape": R}`, R 2–10⁴ *(pending)*. First |z|²: not finite, it escaped at n with ν = n;
    above R², it escaped at n with ν = n + 1 − ln(ln|z| / ln R) / ln d where `degree` d is given
    (a whole number 2–16 or a slider whose range lies in 2–16, rounded), else ν = n. Then
    w ← z, z ← `step`. Escaped: the cyclic colour at t = ν/`cycle` − ⌊ν/`cycle`⌋.
  - `{"converge": ε, "color": "count" | "angle"}`, ε 10⁻¹⁰–10⁻² *(pending)*, no `degree`. The
    step s = `step` − z; w ← z, z ← `step`. |s|² or |z|² not finite: `inside`. |s|² < ε:
    converged at n, the cyclic colour at t = n/`cycle` (`count`) or atan2(Im z, Re z)/2π
    (`angle`), each less ⌊t⌋.
  - Never escaped nor converged: `inside`.
  - A |z|² or |s|² past f32's largest (3.4028234663852886 × 10³⁸) counts as not finite, as it
    is on the GPU, which computes in f32.
- **GPU work** *(pending)*: `iterations` × (the step's cost + 25) at most 160,000, the cost
  summed over its ops: `*` 2, `/` 4, `exp` 11, `sin`, `cos`, `sinh`, `cosh` 16, `^`e 2·(e's
  bits + its one bits − 1) (by a slider, the costliest whole number in its range rounded half
  to even: 15 costs more than 16), an n-argument `+` or `*`
  n − 1 times, every other op 1. About 480 ms for a settle draw at 1920×1080 on an M1 (Capy's
  bench/manim/reports/2026-12-03-iterate-gpu-cost.md).

The page writes the trees as WGSL in f32 (vec2f), the sliders' values as the shader's numbers.
Per move, the trees count once toward the 4,000,000 nodes, as a field's `f`.

## The exporter's check
`fractal={"kernel": "iterate", …}` takes `window`, `z0`, `c` and `step` as expressions (complex
for the last three: `"(abs(re(z)) + i*abs(im(z)))^n + c"`), `stop`, `degree` (a number or a
slider's name), `iterations` (300), `cycle` (32), `colors` and `inside`. `designs.Fractal("iterate",
…)` draws the image from `z0` and `c` (numbers or functions of p) and `step` (a function of z,
c, w and p, each the pixels still iterating), in float64. The check is addendum 4's: at 5 values
of each slider, 99% of the image's pixels within 2/255 of the formula's picture.
