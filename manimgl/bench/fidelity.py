"""Fidelity of a ManimGL scene's drawn film: sampled frames of the drawn form, drawn by ManimGX's
headless player, against ManimGL's own render of the same frames.

usage: python fidelity.py <scene.py> <Scene> <out dir> [--every N] [--width W --height H --fps F]

Exports the scene in both forms (`--form auto`), keeping the drawn form's take, and grabs
ManimGL's raw frame (lossless, before any H.264) every N frames as ManimGL emits it. The take is
what the drawn film holds before its arrays are quantized: ManimGX's `_engine.Replay` draws it.
Prints one JSON line: frames compared, worst and median PSNR (RGB), the worst frame, and the
film sizes (drawn, video, and the form auto keeps). With --png, writes each compared frame to the
out dir, the drawn film's on the left and ManimGL's on the right.
"""

import argparse
import json
import sys
from pathlib import Path

import numpy as np


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("scene")
    ap.add_argument("name")
    ap.add_argument("out")
    ap.add_argument("--every", type=int, default=10)
    ap.add_argument("--width", type=int, default=1280)
    ap.add_argument("--height", type=int, default=720)
    ap.add_argument("--fps", type=int, default=30)
    ap.add_argument("--png", action="store_true")
    a = ap.parse_args()
    out = Path(a.out).resolve()
    out.mkdir(parents=True, exist_ok=True)

    from cmv_manimgl import export as ex_mod
    from cmv_manimgx import cmv

    grabbed: dict[int, np.ndarray] = {}
    o_frame = ex_mod.Run.frame

    def frame(self, scene):
        if self.frames % a.every == 0:
            raw = scene.camera.get_raw_fbo_data()
            img = np.frombuffer(raw, np.uint8).reshape(a.height, a.width, 4)[::-1, :, :3]
            grabbed[self.frames] = img.copy()
        return o_frame(self, scene)

    ex_mod.Run.frame = frame
    take = out / f"{a.name}.take"
    film = out / f"{a.name}.cmv"
    settings = ex_mod.Settings(
        form="auto", width=a.width, height=a.height, fps=a.fps, take=str(take)
    )
    summary = ex_mod.export(a.scene, str(film), name=a.name, settings=settings)
    cmv.validate(film.read_bytes())

    from manimgx import _engine

    replay = _engine.Replay(take.read_bytes())
    assert replay.frames == summary["frames"], (replay.frames, summary["frames"])
    w, h = replay.size
    psnr, worst = [], None
    for f, gl in sorted(grabbed.items()):
        drawn = np.frombuffer(replay.render(f), np.uint8).reshape(h, w, 4)[..., :3]
        d = drawn.astype(np.float64) - gl
        mse = float((d**2).mean())
        p = 99.0 if mse == 0 else 10 * np.log10(255**2 / mse)
        psnr.append(p)
        if worst is None or p < worst[0]:
            worst = (p, f)
        if a.png:
            from PIL import Image

            pair = np.concatenate([drawn, gl], 1)
            Image.fromarray(pair).save(out / f"{a.name}-{f:04d}.png")
    take.unlink()
    print(
        json.dumps(
            {
                "scene": a.name,
                "frames": summary["frames"],
                "compared": len(psnr),
                "psnr_min": round(min(psnr), 1),
                "psnr_median": round(float(np.median(psnr)), 1),
                "worst_frame": worst[1],
                "drawn_MB": summary.get("drawn_MB"),
                "video_MB": summary.get("video_MB"),
                "kept": summary["form"],
                "kept_MB": summary["MB"],
                "not_drawn": summary["not_drawn"],
                "drawn_parts_MB": summary["drawn_parts_MB"],
                "render_s": summary["render_s"],
            }
        )
    )


if __name__ == "__main__":
    sys.exit(main())
