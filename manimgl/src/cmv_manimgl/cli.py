"""cmv-manimgl: export a ManimGL scene to a CMV film.

cmv-manimgl export scene.py [SceneName] -o film.cmv [--form auto|drawn|video]
"""

import argparse
import json
import shutil
import sys
from pathlib import Path

from cmv_manimgx import cmv


def main(argv: list[str] | None = None) -> None:
    ap = argparse.ArgumentParser(
        prog="cmv-manimgl", description="ManimGL scenes as CMV films."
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
        help="drawn: what ManimGX's player draws; video: ManimGL's frames as H.264;"
        " auto: the smaller (default)",
    )
    ex.add_argument(
        "--path",
        action="append",
        default=[],
        help="another folder the scene imports from",
    )
    ex.add_argument("--take", help="also keep the drawn form's ManimGX take here")
    ex.add_argument("--width", type=int, default=1280)
    ex.add_argument("--height", type=int, default=720)
    ex.add_argument("--fps", type=int, default=30)
    ex.add_argument(
        "--crf", type=int, default=23, help="H.264 quality (lower: better, larger)"
    )
    ex.add_argument(
        "--json", action="store_true", help="print the summary as one JSON line"
    )
    args = ap.parse_args(argv)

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
    from .export import Settings, export  # imports manimlib: only when exporting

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
    try:
        summary = export(
            args.scene, str(Path(out).resolve()), name=args.name, settings=settings
        )
    except KeyboardInterrupt:
        sys.exit("stopped: no film written")
    if args.json:
        print(json.dumps(summary))
        return
    sizes = ", ".join(
        f"{k[:-3]} {v} MB" for k, v in summary.items() if k in ("drawn_MB", "video_MB")
    )
    print(
        f"{out}: {summary['form']} film, {summary['seconds']} s, {summary['MB']} MB ({sizes})"
    )
    if summary["not_drawn"]:
        print(f"not in the drawn form: {', '.join(summary['not_drawn'])}")
