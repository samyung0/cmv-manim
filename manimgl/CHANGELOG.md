# Changelog

## 0.1.0 (unreleased)

### Added

- `cmv-manimgl export scene.py [Scene] -o film.cmv [--form drawn|video|auto]`: a ManimGL scene
  (stock `manimgl==1.7.2`) as a CMV film, written by `cmv-manimgx`.
- The video form: ManimGL's own frames, read from its framebuffer as it emits them, as one H.264
  segment a second; `add_sound` as AAC.
- The drawn form: each frame translated into ManimGX mobjects and recorded through ManimGX's
  feeder and cmv-manimgx's recorder. Paths (quadratic Béziers raised exactly to cubics, fill and
  stroke in ManimGL's batch order, ManimGL's fill opacity and fill borders, strokes constant on
  screen), surfaces (ManimGL's shading per vertex), dot clouds, images and the camera frame
  (ManimGL's projection, `fix_in_frame`). Unchanged objects are not sent again; moved ones keep
  their shape; `ShowCreation`/`Write` reveal and straight `Transform` blend shapes already sent.
- `Scene.next_section(name)` (ManimGX's name), added at run time: slides.
- `bench/fidelity.py` and five scenes: the drawn form's frames against ManimGL's render (PSNR).
