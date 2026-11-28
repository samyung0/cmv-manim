# Changelog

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
