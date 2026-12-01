"""cmv-manimgx: export a ManimGX scene to a CMV film, or check a film before uploading it.

cmv-manimgx export scene.py [SceneName] -o film.cmv [--form auto|drawn|video] [--ce]
cmv-manimgx validate film.cmv
cmv-manimgx preview scene.py [SceneName] | film.cmv     the film in Capy's player, again on save
cmv-manimgx inspect film.cmv [-t 0,2.5,end] [--set name=value] [-o sheet.png]

What a command writes goes to stdout, one line per file; errors go to stderr. Exit 0 on success,
1 when the scene or film fails, 2 when the command is wrong.
"""

import argparse
import json
import shutil
import sys
from pathlib import Path

from . import cmv


def main(argv: list[str] | None = None) -> None:
    ap = argparse.ArgumentParser(
        prog="cmv-manimgx", description="ManimGX scenes as CMV films."
    )
    sub = ap.add_subparsers(dest="command", required=True)
    ex = sub.add_parser("export", help="run a scene and write its film")
    ex.add_argument("scene", help="the scene file")
    ex.add_argument(
        "name", nargs="?", help="the Scene class (default: the file's first)"
    )
    ex.add_argument("-o", "--out", help="the film to write (default: <SceneName>.cmv)")
    ex.add_argument(
        "--form",
        choices=["auto", "drawn", "video"],
        default="auto",
        help="drawn: what the engine draws; video: H.264 frames; auto: the smaller (default)",
    )
    ex.add_argument(
        "--ce",
        action="store_true",
        help="the file is Manim CE code: its `manim` imports resolve to manimgx",
    )
    ex.add_argument(
        "--path",
        action="append",
        default=[],
        help="another folder the scene imports from",
    )
    ex.add_argument("--take", help="also keep the original ManimGX take here")
    ex.add_argument("--width", type=int, default=1280)
    ex.add_argument("--height", type=int, default=720)
    ex.add_argument("--fps", type=int, default=30)
    ex.add_argument(
        "--crf", type=int, default=23, help="H.264 quality (lower: better, larger)"
    )
    ex.add_argument(
        "--json", action="store_true", help="print the summary as one JSON line"
    )
    va = sub.add_parser(
        "validate", help="check a film's structure, as the server does on upload"
    )
    va.add_argument("film")
    pv = sub.add_parser(
        "preview",
        help="play a scene's film in Capy's player on a local page, exported again on each save",
        description="Serves a local page (127.0.0.1) that plays the film in Capy's own player and"
        " opens it in the browser. A scene is exported first, then again each time it, or a module"
        " beside it that it imports, is saved; the page keeps its place, and an export's error shows"
        " above the last good film. A .cmv film is read again when it changes. Ctrl+C stops.",
    )
    pv.add_argument("scene", help="the scene file (.py), or a film (.cmv)")
    pv.add_argument(
        "name", nargs="?", help="the Scene class (default: the file's first)"
    )
    pv.add_argument(
        "--form",
        choices=["auto", "drawn", "video"],
        default="auto",
        help="as for export",
    )
    pv.add_argument("--ce", action="store_true", help="as for export")
    pv.add_argument("--path", action="append", default=[], help="as for export")
    pv.add_argument(
        "--port", type=int, default=0, help="the page's port (default: a free one)"
    )
    pv.add_argument(
        "--no-open", action="store_true", help="print the page's address only"
    )
    ins = sub.add_parser(
        "inspect",
        help="the frames Capy's player shows at given times, as a storyboard PNG",
        description="Plays the film in Capy's own player in your Google Chrome, headless, and"
        " writes the frames it shows at the times asked (default: each slide's end) as storyboard"
        " sheets, six to a sheet. A time in a slide with a slider set shows that slide's end, where"
        " its sliders apply. Needs `pip install 'cmv-manimgx[inspect]'` and Chrome with WebGPU.",
    )
    ins.add_argument("film")
    ins.add_argument(
        "-t",
        "--time",
        action="append",
        default=[],
        help="seconds from the start, or 'end'; several: repeat -t or separate with commas",
    )
    ins.add_argument(
        "--set",
        action="append",
        default=[],
        metavar="NAME=VALUE",
        help="a slider's value (repeatable)",
    )
    ins.add_argument(
        "-o", "--out", help="the sheet (.png; default: <film>.storyboard.png beside it)"
    )
    args = ap.parse_args(argv)

    if args.command == "preview":
        preview(args)
        return
    if args.command == "inspect":
        from . import storyboard

        try:
            written, shots = storyboard.inspect(
                Path(args.film),
                args.time,
                args.set,
                Path(args.out) if args.out else None,
            )
        except storyboard.Usage as e:
            print(f"error: {e}", file=sys.stderr)
            sys.exit(2)
        except storyboard.Failure as e:
            sys.exit(f"error: {e}")
        for sheet in written:
            print(sheet)
        for shot in shots:
            print(f"  {shot.label}")
        return

    if args.command == "validate":
        try:
            meta = cmv.validate(Path(args.film).read_bytes())
        except cmv.Invalid as e:
            sys.exit(f"invalid: {e}")
        print(
            f"valid: {meta['form']} film, {meta['width']}×{meta['height']}, {meta['frames'] / meta['fps']:.1f} s"
        )
        return

    # refused before rendering: Capy refuses a film past these (cmv.LIMITS)
    if not cmv.fits(args.width, args.height) or not 1 <= args.fps <= cmv.LIMITS["fps"]:
        sys.exit(
            f"films are at most {cmv.LIMITS['long_side']}×{cmv.LIMITS['short_side']}"
            f" (either way round) at {cmv.LIMITS['fps']} fps"
        )
    if args.form != "drawn" and not shutil.which("ffmpeg"):
        sys.exit(
            "ffmpeg is needed for the video form: install it, or pass --form drawn"
        )
    from .export import Settings, export  # imports manimgx: only when exporting

    settings = Settings(
        form=args.form,
        width=args.width,
        height=args.height,
        fps=args.fps,
        crf=args.crf,
        take=args.take,
        paths=args.path,
    )
    out = args.out or f"{args.name or Path(args.scene).stem}.cmv"
    summary = export(
        args.scene,
        str(Path(out).resolve()),
        name=args.name,
        ce=args.ce,
        settings=settings,
    )
    if args.json:
        print(json.dumps(summary))
    else:
        sizes = ", ".join(
            f"{k[:-3]} {v} MB"
            for k, v in summary.items()
            if k in ("drawn_MB", "video_MB")
        )
        print(
            f"{out}: {summary['form']} film, {summary['seconds']} s, {summary['MB']} MB ({sizes})"
        )


def preview(args) -> None:
    from . import serve

    path = Path(args.scene)
    if not path.is_file():
        print(f"error: {path}: no such file", file=sys.stderr)
        sys.exit(2)
    if path.suffix == ".cmv":
        if args.name:
            print("error: a film has no scenes to pick; drop the name", file=sys.stderr)
            sys.exit(2)
        try:
            serve.preview_film(path, args.port, not args.no_open)
        except cmv.Invalid as e:
            sys.exit(f"error: {path}: invalid: {e}")
        except serve.PortTaken as e:
            print(f"error: {e}", file=sys.stderr)
            sys.exit(2)
        return
    flags = ["--form", args.form] + (["--ce"] if args.ce else [])
    for folder in args.path:
        flags += ["--path", folder]
    try:
        serve.preview_scene(path, args.name, flags, args.port, not args.no_open)
    except serve.PortTaken as e:
        print(f"error: {e}", file=sys.stderr)
        sys.exit(2)
