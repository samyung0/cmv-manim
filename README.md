# cmv-manim

Exporters that turn Manim scenes into CMV films: one file that
[Capy Notebook](https://github.com/samyung0/capy-notebook) plays in the browser without running
any Python. You render on your own computer and upload the `.cmv` file; the server only checks
its structure.

| Exporter | Runs | Folder |
| --- | --- | --- |
| `cmv-manimgx` | [ManimGX](https://github.com/academa-labs/manimgx) scenes, and Manim CE files with `--ce` | [`manimgx/`](manimgx/) |

Files written for ManimGL (`from manimlib import *`) need their own exporter, which is planned.

The CMV format is described in [`manimgx/src/cmv_manimgx/cmv.py`](manimgx/src/cmv_manimgx/cmv.py).

MIT licensed ([`LICENSE`](LICENSE)).
