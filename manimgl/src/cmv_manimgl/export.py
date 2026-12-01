"""Export a ManimGL scene (`from manimlib import *`, manimgl 1.7.2) to a CMV film, drawn or video.

The scene runs as `manimgl` runs it without a window, with its file writer's `write_frame`
replaced: each frame ManimGL emits is

    video   ManimGL's own render (`camera.get_raw_fbo_data()`: RGBA, rows from the bottom),
            encoded as one H.264 segment a second (cmv_manimgx's `video_chunk`);
    drawn   the scene translated into ManimGX mobjects (translate.py) and recorded by ManimGX's
            `Film`, whose recorder cmv_manimgx replaces with its `Exporter`, as for a ManimGX
            scene: the same feeder, uploads, records and film writer.

    form="auto"    both, and the smaller is kept

ManimGL has no sections: `Scene.next_section(name)` (ManimGX's name) is added to its Scene here,
and marks a slide that starts at the next frame. A sound placed with `add_sound` goes into both
forms (the drawn form's take, the video form's AAC track).

ManimGL is patched at run time, not forked: its file writer's `write_frame` (frames), its
camera's `capture` (skipped when only the drawn form is made), its Scene (`next_section`), its
VMobject's `pointwise_become_partial` and Mobject's `interpolate` (noting a part's source and
a morph's ends: translate.partial, translate.morph), and
ManimGX's `feed.view` (which reads ManimGL's camera through translate.Camera).
"""

import importlib.util
import io
import os
import sys
import tempfile
import time
from fractions import Fraction
from pathlib import Path

import numpy as np
from cmv_manimgx import export as gx
from cmv_manimgx.export import Settings

__all__ = ["Settings", "export"]


def manimlib(width: int, height: int, fps: int):
    """Import ManimGL for this film's size: it reads its resolution from the command line as
    it is first imported (its frame's width follows the aspect ratio), so that line is ours."""
    if "manimlib" not in sys.modules:
        argv = sys.argv
        sys.argv = ["manimgl", "-r", f"{width}x{height}", "--fps", str(fps)]
        try:
            import manimlib  # noqa: F401
        finally:
            sys.argv = argv
    from manimlib.config import manim_config

    if tuple(manim_config.camera.resolution) != (width, height):
        raise RuntimeError(
            f"ManimGL was imported at {manim_config.camera.resolution}, not {width}×{height}:"
            " export one film per process"
        )
    manim_config.camera.fps = fps  # (the command line leaves it a string)
    return sys.modules["manimlib"]


class Run:
    """One scene's export: what its frames are made into as ManimGL emits them."""

    def __init__(self, settings: Settings):
        self.s = settings
        self.drawn = settings.form in ("drawn", "auto")
        self.video = settings.form in ("video", "auto")
        self.frames = 0
        self.sections: list[dict] = []
        self.chunks: list = []  # video form
        self.rgb: list[bytes] = []  # the video chunk being gathered
        self.rgb_first = 0
        self.film = self.translator = None
        self.translate_s = 0.0
        self.capture_s = 0.0

    # ── the scene's hooks ──
    def frame(self, scene) -> None:
        """A frame emitted (SceneFileWriter.write_frame)."""
        s = self.s
        if self.video:
            t0 = time.perf_counter()
            raw = scene.camera.get_raw_fbo_data()
            img = np.frombuffer(raw, np.uint8).reshape(s.height, s.width, 4)
            if not self.rgb:
                self.rgb_first = self.frames
            self.rgb.append(np.ascontiguousarray(img[::-1, :, :3]).tobytes())
            if len(self.rgb) == s.fps:
                self.flush_video()
            self.capture_s += time.perf_counter() - t0
        if self.drawn:
            if self.translator is None:
                from .translate import Translator

                self.translator = Translator(scene)
            t0 = time.perf_counter()
            camera, mobjects = self.translator.frame()
            self.film.record(camera, mobjects)
            self.translate_s += time.perf_counter() - t0
        self.frames += 1

    def section(self, name: str, type: str, notes: str) -> None:
        """A slide begins at the next frame (Scene.next_section)."""
        if self.sections and self.sections[-1]["frame"] == self.frames:
            self.sections.pop()  # a section with no frame gives way to the next
        self.sections.append({"name": name, "frame": self.frames})
        if self.film is not None:
            self.film.section(name, Fraction(self.frames, self.s.fps), type, notes)

    def flush_video(self) -> None:
        if self.rgb:
            s, n = self.s, len(self.rgb)
            rgb = b"".join(self.rgb)
            self.chunks.append(gx.video_chunk(rgb, s.width, s.height, self.rgb_first, n))
            self.rgb = []

    # ── the film ──
    def slides(self) -> list[list]:
        """[start, end, title] per section (seconds), if there are several (as cmv_manimgx's
        `Exporter.slides`, whose sections begin with an unnamed one at 0)."""
        sections = list(self.sections)
        if not sections or sections[0]["frame"] > 0:
            sections.insert(0, {"name": "unnamed", "frame": 0})
        if len(sections) < 2:
            return []
        fps = self.s.fps
        ends = [x["frame"] for x in sections[1:]] + [self.frames]
        return [[x["frame"] / fps, e / fps, x["name"]] for x, e in zip(sections, ends)]

    def sound(self, scene) -> bytes | None:
        """The scene's sounds as one 16-bit WAV file as long as the film, or None."""
        writer = scene.file_writer
        if not getattr(writer, "includes_sound", False):
            return None
        from manimgx.audio.sound import RATE

        segment = writer.audio_segment.set_frame_rate(RATE).set_sample_width(2)
        length = round(self.frames / self.s.fps * 1000)
        segment = segment[:length]
        if len(segment) < length:
            from pydub import AudioSegment

            segment += AudioSegment.silent(length - len(segment), frame_rate=RATE)
        out = io.BytesIO()
        segment.export(out, format="wav")
        return out.getvalue()


RUN: list[Run] = []


def install() -> None:
    """Patch ManimGL's file writer, camera and Scene, and ManimGX's view (see the docstring),
    once."""
    if RUN:
        return
    from manimgx.rendering import feed
    from manimlib.camera.camera import Camera
    from manimlib.scene.scene import Scene
    from manimlib.mobject.mobject import Mobject
    from manimlib.mobject.types.vectorized_mobject import VMobject
    from manimlib.utils.paths import straight_path
    from manimlib.scene.scene_file_writer import SceneFileWriter

    from . import translate

    def write_frame(self, camera):
        RUN[-1].frame(self.scene)

    o_capture = Camera.capture

    def capture(self, *mobjects):
        if RUN and not RUN[-1].video:
            return  # nothing reads ManimGL's pixels
        return o_capture(self, *mobjects)

    def next_section(
        self, name: str = "unnamed", type: str = "default.normal", notes: str = ""
    ):
        """Begin a slide at the next frame: the film stops at each slide's end."""
        if not self.skip_animations:
            RUN[-1].section(name, type, notes)

    VMobject.pointwise_become_partial = translate.partial(
        VMobject.pointwise_become_partial
    )
    Mobject.interpolate = translate.morph(Mobject.interpolate, straight_path)
    SceneFileWriter.write_frame = write_frame
    Camera.capture = capture
    Scene.next_section = next_section
    feed.view = translate.view


def load_scene(path: Path, name: str | None, paths: list[str]) -> type:
    """The ManimGL Scene class `name` of the file at `path` (its first if None)."""
    from manimlib.scene.scene import Scene

    sys.path[:0] = [str(path.parent), *(str(Path(p).resolve()) for p in paths)]
    os.chdir(path.parent)  # scenes read their assets relative to their folder
    spec = importlib.util.spec_from_file_location("scene", path)
    module = importlib.util.module_from_spec(spec)
    sys.modules["scene"] = module
    spec.loader.exec_module(module)
    if name:
        return getattr(module, name)
    scenes = [
        v
        for v in vars(module).values()
        if isinstance(v, type) and issubclass(v, Scene) and v.__module__ == "scene"
    ]
    if not scenes:
        raise ValueError(f"{path.name} defines no Scene")
    return scenes[0]


def export(
    scene: str, out: str, name: str | None = None, settings: Settings | None = None
) -> dict:
    """Run the ManimGL scene and write its film to `out`. Returns what was written: the form,
    both forms' sizes (auto), times, and the kinds of mobject the drawn form could not draw.
    Every export of a process has the first's size and frame rate: ManimGL takes them as it
    is imported."""
    s = settings or Settings()
    manimlib(s.width, s.height, s.fps)
    gx.configure(s)
    install()
    src, out_path = Path(scene).resolve(), Path(out).resolve()
    run = Run(s)
    RUN.append(run)
    with tempfile.TemporaryDirectory() as tmp:
        take = str(Path(s.take).resolve()) if s.take else str(Path(tmp) / "scene.take")
        kind = load_scene(src, name, s.paths)
        t0 = time.perf_counter()
        with open(take, "wb") as f:
            if run.drawn:
                from manimgx.rendering.film import Film

                run.film = Film(take=f.write)
            instance = kind(file_writer_config={"write_to_movie": False})
            instance.run()
            # ManimGL's run() swallows Ctrl+C and returns: never write a cut film
            if instance.file_writer.ended_with_interrupt:
                raise KeyboardInterrupt
            run.flush_video()
            wav = run.sound(instance)
            if run.film is not None:
                if wav is not None:
                    run.film.soundtrack = lambda: wav_array(wav)
                run.film.close()
        render_s = time.perf_counter() - t0
        said = {"slides": run.slides(), "captions": []}
        forms, parts = {}, {}
        if run.drawn:
            ex = gx.EXPORTERS[-1]
            forms["drawn"] = gx.drawn_film(ex, kind.__name__, said)
            draw_bytes, raw = sum(len(c[0]) for c in ex.chunks), sum(ex.raw.values()) or 1
            parts = {
                k: round(draw_bytes * v / raw / 1e6, 3) for k, v in ex.raw.most_common()
            }
        if run.video:
            meta = {
                "cmv": gx.cmv.VERSION,
                "width": s.width,
                "height": s.height,
                "fps": float(s.fps),
                "form": "video",
                "scene": kind.__name__,
                "tracks": [{"width": s.width, "height": s.height, "alpha": False}],
                **said,
            }
            forms["video"] = gx.film(meta, run.chunks, gx.aac(wav) if wav else None)
    form = min(forms, key=lambda k: len(forms[k]))
    out_path.write_bytes(forms[form])
    unsupported = sorted(run.translator.unsupported) if run.translator else []
    return {
        "scene": kind.__name__,
        "frames": run.frames,
        "seconds": round(run.frames / s.fps, 1),
        "form": form,
        "MB": round(len(forms[form]) / 1e6, 3),
        **{f"{k}_MB": round(len(v) / 1e6, 3) for k, v in forms.items()},
        "drawn_parts_MB": parts,
        "render_s": round(render_s, 2),
        "translate_s": round(run.translate_s, 2),
        "video_s": round(run.capture_s, 2),
        "not_drawn": unsupported,
    }


def wav_array(wav: bytes) -> np.ndarray:
    """A 16-bit WAV file as ManimGX's soundtrack: floats, one column per channel."""
    import wave

    with wave.open(io.BytesIO(wav)) as w:
        n, channels = w.getnframes(), w.getnchannels()
        data = np.frombuffer(w.readframes(n), "<i2").reshape(-1, channels)
    return data.astype(np.float32) / 32768.0
