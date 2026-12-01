# cmv-manim

Exporters that turn Manim scenes into CMV films: one file that
[Capy Notebook](https://github.com/samyung0/capy-notebook) plays in the browser without running
any Python. You render on your own computer and upload the `.cmv` file; the server only checks
its structure.

| Exporter | Runs | Folder |
| --- | --- | --- |
| `cmv-manimgx` | [ManimGX](https://github.com/academa-labs/manimgx) scenes, and Manim CE files with `--ce` | [`manimgx/`](manimgx/) |
| `cmv-manimgl` | [ManimGL](https://github.com/3b1b/manim) scenes (`from manimlib import *`, `manimgl==1.7.2`), written by `cmv-manimgx` | [`manimgl/`](manimgl/) |

Either exporter's films play locally in Capy's own player: `cmv-manimgx preview film.cmv` (or a
ManimGX scene, exported again on each save) and `cmv-manimgx inspect film.cmv` for storyboard
pictures ([`manimgx/README.md`](manimgx/README.md)).

The CMV format is described in [`manimgx/src/cmv_manimgx/cmv.py`](manimgx/src/cmv_manimgx/cmv.py).

MIT licensed ([`LICENSE`](LICENSE)).
