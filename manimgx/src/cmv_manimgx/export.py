"""Export a ManimGX scene to a CMV film (see cmv.py), drawn or video.

The scene runs as `render(take=…)` runs it, with the take's recorder replaced by ours: every
upload and frame the feeder hands it is encoded into the drawn form, while the real recorder
writes the original take beside it. The video form is that take drawn by ManimGX's headless
player, every frame as H.264.

    form="drawn"   the drawn form
    form="video"   the video form
    form="auto"    both, and the smaller is kept

A scene with interactive objects (`interactive`) or a marked view (`interactive_view`) is
exported drawn unless the video form is asked for (a video can't be posed or turned: it only
plays). Each tagged object's records carry its id in their flags' top 16 bits from the feeder (a
record the player never reads there), lifted out here into OWNERS (cmv.py) before anything is
written. This patches ManimGX 0.1.1's
feeder at run time (`make_record`, as for bases): the published wheel can't be changed without a
native rebuild. A values object's stops (`interactive(tracker, values=…)`) are rendered as its
section ends (`Film.section` and `Film.close`, patched too): the section's last frame again per
value, written as STOP messages.

Both forms' headers carry the film's slides and captions; a video film carries its sound after
its chunks (cmv.py).
"""

import importlib.metadata
import importlib.util
import json
import os
import struct
import subprocess
import sys
import tempfile
import time
from collections import Counter
from dataclasses import dataclass, field
from itertools import pairwise
from pathlib import Path

import manimgx as m
import numpy as np
import zstandard
from manimgx import _engine
from manimgx.config import config
from manimgx.drawing.geometry import Lattice
from manimgx.rendering import feed
from manimgx.rendering import film as film_module

from . import cmv
from .interactive import OBJECTS, STOPS, TAG, VIEW, handle_at
from .live import LIVES, SLIDERS, settle
from .live import header as live_header


@dataclass
class Settings:
    form: str = "auto"  # drawn | video | auto
    width: int = 1280
    height: int = 720
    fps: int = 30
    crf: int = (
        23  # H.264 quality of video films and image tracks (lower: better, larger)
    )
    level: int = 9  # zstd level of draw parts
    q_geometry: float = 65536.0  # steps per unit: paths
    q_surface: float = 1048576.0  # surfaces and meshes
    q_points: float = 4096.0  # point clouds
    q_rows: float = 1024.0  # colour rows
    video_min_pixels: int = (
        65536  # images this large that change every frame become a track
    )
    take: str | None = (
        None  # where the original take is written (a temporary file if None)
    )
    paths: list[str] = field(
        default_factory=list
    )  # more folders the scene imports from


S = Settings()
Q: dict = {}
Z = zstandard.ZstdCompressor()

# the object being recorded, and which of its uploads this is (its role), for bases
CUR = {"id": None, "roles": Counter(), "lattice": None}
o_make, o_mesh = feed.Feeder.make_record, feed.Feeder.mesh


OWNER = 48  # a record's flags from this bit: its interactive object's id (0: none)
OWNED = np.uint64(0xFFFF << OWNER)


def make_record(self, mob, *a, **k):
    CUR["id"], CUR["roles"] = id(mob), Counter()
    try:
        made = o_make(self, mob, *a, **k)
    finally:
        CUR["id"] = None
    tag = mob.__dict__.get(TAG)
    if made is None or not tag:
        return made
    record, keys = made
    flags = struct.unpack_from("<Q", record, 56)[0] | tag << OWNER
    return record[:56] + struct.pack("<Q", flags) + record[64:], keys


def owners(records: bytes) -> tuple[bytes, list[tuple[int, int, int]]]:
    """Records without their objects' ids, and the runs of them each object makes (first record,
    records, object)."""
    R = np.frombuffer(records, np.uint8).reshape(-1, cmv.RECORD_BYTES)
    flags = R[:, 56:64].copy().view("<u8")[:, 0]
    ids = (flags >> np.uint64(OWNER)).astype(np.int64)
    if not ids.any():
        return records, []
    R = R.copy()
    R[:, 56:64] = (flags & ~OWNED).view(np.uint8).reshape(-1, 8)
    edges = np.flatnonzero(np.diff(ids, prepend=0, append=0))
    runs = [(int(a), int(b - a), int(ids[a])) for a, b in pairwise(edges) if ids[a]]
    return R.tobytes(), runs


def mesh(self, shape, topology, uvs, steps=0):
    lattice = topology if isinstance(topology, Lattice) else None
    CUR["lattice"] = (shape, lattice, uvs, steps) if lattice is not None else None
    try:
        return o_mesh(self, shape, topology, uvs, steps)
    finally:
        CUR["lattice"] = None


def repeat(q: np.ndarray) -> int:
    """How many times each row repeats in place (a lattice's cell rows, one per refined vertex)."""
    if len(q) < 2:
        return 1
    change = np.flatnonzero(np.any(q[1:] != q[:-1], axis=1)) + 1
    k = int(np.gcd.reduce(np.diff(np.r_[0, change, len(q)])))
    return k if k > 1 and np.array_equal(np.repeat(q[::k], k, axis=0), q) else 1


class Video:
    """An image that changes every frame: its frames for the chunk being written, then encoded
    as that chunk's segment (colour and alpha apart)."""

    def __init__(self, w: int, h: int):
        self.w, self.h, self.frames = w, h, 0
        self.first, self.colour, self.alpha = 0, [], []

    def add(self, rgba: np.ndarray):
        self.colour.append(np.ascontiguousarray(rgba[..., :3]).tobytes())
        self.alpha.append(np.ascontiguousarray(rgba[..., 3]).tobytes())
        self.frames += 1

    def segment(self, out: cmv.Out, track: int):
        colour = cmv.h264(b"".join(self.colour), self.w, self.h, "rgb24", S.crf, S.fps)
        alpha = cmv.h264(b"".join(self.alpha), self.w, self.h, "gray", 18, S.fps)
        cmv.put_segment(out, track, self.first, colour, alpha)
        self.first, self.colour, self.alpha = self.frames, [], []


class Exporter:
    """Stands in for `_engine.Recorder`: the same calls, encoded into CMV."""

    def __init__(self, width, height, fps):
        self.real = REAL(width, height, fps)
        self.meta = {
            "cmv": cmv.VERSION,
            "width": width,
            "height": height,
            "fps": float(fps),
        }
        self.ids: dict[int, int] = {}
        self.arrays: dict[
            tuple[int, int], np.ndarray
        ] = {}  # (key id, role) -> quantized ints
        self.parent: dict[tuple[int, int], tuple[int, int] | None] = {}
        self.written: dict[
            tuple[int, int], int
        ] = {}  # (key id, role) -> chunk it was written in
        self.slots: dict[
            tuple, tuple[int, int]
        ] = {}  # (object, op, role) -> its last array
        self.out = cmv.Out()
        self.chunks: list[
            tuple[bytes, bytes, int, int]
        ] = []  # draw part, video part, first frame, frames
        self.frames = self.chunk_first = 0
        self.prev_records = self.prev_records2 = None
        self.prev_view = self.prev_view2 = None
        self.raw = Counter()  # uncompressed bytes per part
        self.videos: dict[tuple, Video] = {}
        self.video_list: list[Video] = []
        self.encode_s = 0.0
        self.runs: list = []  # the interactive objects' records in the last frame
        self.noted = 0  # interactive objects the film's notes list
        # what the director's notes say of the film, for the header (as the player reads them)
        self.plays: list[dict] = []
        self.sections: list[dict] = []
        self.captions: list[dict] = []
        self.sound_file: bytes | None = None

    # ── helpers ──
    def id(self, key: int) -> int:
        if key == 0:
            return 0
        if key not in self.ids:
            self.ids[key] = len(self.ids) + 1
        return self.ids[key]

    def slot(self, op: int) -> tuple | None:
        if CUR["id"] is None:
            return None
        CUR["roles"][op] += 1
        return (CUR["id"], op, CUR["roles"][op])

    def array(self, part: str, kid: int, role: int, q: np.ndarray, slot, points: bool):
        """Write one array, coded against the same object's last array in this role."""
        base_ref = self.slots.get(slot + (role,)) if slot is not None else None
        base = self.arrays.get(base_ref) if base_ref else None
        base2_ref = self.parent.get(base_ref) if base_ref else None
        base2 = self.arrays.get(base2_ref) if base2_ref else None
        coding, r = cmv.code(q, base, base2, points)
        if np.abs(r).max(initial=0) >= 2**31:
            raise OverflowError(
                f"{part}: a value does not fit 32 bits; lower its precision"
            )
        start = len(self.out.parts)
        self.out.u8(coding)
        if coding != cmv.ALONE:
            self.out.u32(base_ref[0])
            if coding == cmv.SECOND:
                self.out.u32(base2_ref[0])
        cmv.put_ints(self.out, r)
        self.raw[part] += sum(len(p) for p in self.out.parts[start:])
        ref = (kid, role)
        self.arrays[ref], self.parent[ref] = (
            q,
            (base_ref if coding != cmv.ALONE else None),
        )
        self.written[ref] = len(self.chunks)
        if base2_ref and base2_ref in self.arrays and coding != cmv.ALONE:
            self.arrays.pop(
                self.parent.get(base2_ref) or (0, 0), None
            )  # three back: no longer a base
        if slot is not None:
            self.slots[slot + (role,)] = ref

    def roll(self):
        """A second's frames written: the next call starts a chunk (so the END stays in the last)."""
        if self.frames - self.chunk_first >= S.fps:
            self.flush()

    def flush(self):
        if not self.out.parts:
            return
        data = self.out.getvalue()
        video = cmv.Out()
        due = [(n, v) for n, v in enumerate(self.video_list) if v.colour]
        if due:
            video.u8(len(due))
            for n, v in due:
                v.segment(video, n)
        self.chunks.append(
            (
                Z.compress(data),
                video.getvalue(),
                self.chunk_first,
                self.frames - self.chunk_first,
            )
        )
        self.chunk_first, self.out = self.frames, cmv.Out()
        cmv.forget(self.arrays, self.parent, self.written, len(self.chunks))

    def timed(fn):
        def wrapper(self, *a, **k):
            t0 = time.perf_counter()
            try:
                return fn(self, *a, **k)
            finally:
                self.encode_s += time.perf_counter() - t0

        return wrapper

    # ── the recorder's calls ──
    @timed
    def add_path(self, key, points, subpaths, centroid_area):
        self.roll()
        if self.real:
            self.real.add_path(key, points, subpaths, centroid_area)
        kid, slot = self.id(key), self.slot(cmv.PATH)
        self.out.u8(cmv.PATH)
        self.out.u32(kid)
        self.out.f32s(list(centroid_area))
        p = np.frombuffer(points, "<f8").reshape(-1, 3)
        self.array(
            "paths", kid, 0, np.round(p * Q["geometry"]).astype(np.int64), slot, True
        )
        s = np.frombuffer(subpaths, "<u4").reshape(-1, 4).astype(np.int64)
        self.array("paths", kid, 1, s, slot, False)

    @timed
    def grow_path(self, key, points, closed=False):
        self.roll()
        if self.real:
            self.real.grow_path(key, points, closed)
        self.out.u8(cmv.GROW)
        self.out.u32(self.id(key))
        self.out.u8(int(closed))
        p = np.round(
            np.frombuffer(points, "<f8").reshape(-1, 3) * Q["geometry"]
        ).astype(np.int64)
        start = len(self.out.parts)
        cmv.put_ints(self.out, np.diff(p, axis=0, prepend=np.zeros((1, 3), np.int64)))
        self.raw["paths"] += sum(len(x) for x in self.out.parts[start:])

    @timed
    def add_points(self, key, vertices):
        self.roll()
        if self.real:
            self.real.add_points(key, vertices)
        kid, slot = self.id(key), self.slot(cmv.POINTS)
        self.out.u8(cmv.POINTS)
        self.out.u32(kid)
        v = np.frombuffer(vertices, "<f4").reshape(-1, 4).astype(np.float64)
        self.array(
            "point clouds",
            kid,
            0,
            np.round(v * Q["points"]).astype(np.int64),
            slot,
            True,
        )

    @timed
    def add_mesh(self, key, points, uvs, normals, triangles, outline=0, block=0):
        self.roll()
        if self.real:
            self.real.add_mesh(key, points, uvs, normals, triangles, outline, block)
        kid, ctx = self.id(key), CUR["lattice"]
        if ctx is not None:
            shape, lattice, grid_uvs, steps = ctx
            _, canonical, _ = shape.affine
            u, v = lattice[0], lattice[1]
            if len(canonical) == (u + 1) * (v + 1) and outline == 4 * steps + 1:
                slot = self.slot(cmv.GRID)
                self.out.u8(cmv.GRID)
                self.out.u32(kid)
                for x in (*lattice[:4], steps):
                    self.out.u32(int(x))
                self.array(
                    "surfaces",
                    kid,
                    0,
                    np.round(canonical * Q["surface"]).astype(np.int64),
                    slot,
                    True,
                )
                uv = (
                    np.zeros((len(canonical), 2))
                    if grid_uvs is None
                    else np.asarray(grid_uvs, float)
                )
                self.array(
                    "surfaces",
                    kid,
                    1,
                    np.round(uv * Q["uv"]).astype(np.int64),
                    slot,
                    False,
                )
                return
        slot = self.slot(cmv.MESH)
        self.out.u8(cmv.MESH)
        self.out.u32(kid)
        self.out.u32(outline)
        self.out.u32(block)
        self.array(
            "meshes",
            kid,
            0,
            np.round(np.frombuffer(points, "<f8").reshape(-1, 3) * Q["surface"]).astype(
                np.int64
            ),
            slot,
            True,
        )
        self.array(
            "meshes",
            kid,
            1,
            np.round(np.frombuffer(uvs, "<f8").reshape(-1, 2) * Q["uv"]).astype(
                np.int64
            ),
            slot,
            False,
        )
        n = (
            np.frombuffer(normals, "<f8").reshape(-1, 3)
            if len(normals)
            else np.zeros((0, 3))
        )
        self.array(
            "meshes", kid, 2, np.round(n * Q["normals"]).astype(np.int64), slot, False
        )
        self.array(
            "meshes",
            kid,
            3,
            np.frombuffer(triangles, "<u4").reshape(-1, 3).astype(np.int64),
            slot,
            False,
        )

    @timed
    def add_rows(self, key, rows):
        self.roll()
        if self.real:
            self.real.add_rows(key, rows)
        kid, slot = self.id(key), self.slot(cmv.ROWS)
        self.out.u8(cmv.ROWS)
        self.out.u32(kid)
        q = np.round(
            np.frombuffer(rows, "<f4").reshape(-1, 4).astype(np.float64) * Q["rows"]
        ).astype(np.int64)
        k = repeat(q)
        self.out.u32(k)
        self.array("colour rows", kid, 0, q[::k], slot, False)

    @timed
    def add_texture(self, key, width, height, rgba):
        self.roll()
        if self.real:
            self.real.add_texture(key, width, height, rgba)
        kid, slot = self.id(key), self.slot(cmv.TEXTURE)
        img = np.frombuffer(rgba, np.uint8).reshape(height, width, 4)
        vkey = (slot, width, height) if slot is not None else None
        if (
            vkey is not None
            and width * height >= S.video_min_pixels
            and (vkey in self.videos or self.slots.get(slot + (0,)))
        ):
            video = self.videos.get(vkey)
            if video is None:
                video = self.videos[vkey] = Video(width, height)
                self.video_list.append(video)
            self.out.u8(cmv.VIDEO_FRAME)
            self.out.u32(kid)
            self.out.u32(self.video_list.index(video))
            self.out.u32(video.frames)
            video.add(img)
            self.raw["image tracks"] += 13
            return
        self.out.u8(cmv.TEXTURE)
        self.out.u32(kid)
        self.out.u32(width)
        self.out.u32(height)
        self.array("images", kid, 0, img.reshape(-1, 4).astype(np.int64), slot, False)

    @timed
    def add_environment(self, id, width, height, rgbe):
        self.roll()
        if self.real:
            self.real.add_environment(id, width, height, rgbe)
        self.out.u8(cmv.ENVIRONMENT)
        for x in (id, width, height):
            self.out.u32(x)
        self.out.bytes_(rgbe)
        self.raw["environment"] += len(rgbe)

    def evict(self, keys):
        pass

    def stored(self):
        return 0, 0

    def records(self, records: bytes, part: str, base=None, base2=None) -> np.ndarray:
        R = np.frombuffer(records, np.uint8).reshape(-1, cmv.RECORD_BYTES)
        keys = R[:, : 8 * cmv.KEY_FIELDS].copy().view("<u8")
        ids = np.array([self.id(int(k)) for k in keys.ravel()], np.int64).reshape(
            keys.shape
        )
        flags = (
            R[:, 56:64].copy().view("<i4").astype(np.int64)
        )  # signed, so every lane fits 32 bits
        floats = cmv.ordered(R[:, 64:].copy().view("<f4"))
        q = np.concatenate([ids, flags, floats], 1)
        coding, r = cmv.code(q, base, base2, False)
        start = len(self.out.parts)
        self.out.u8(coding)
        cmv.put_ints(self.out, r)
        self.raw[part] += sum(len(p) for p in self.out.parts[start:])
        return q

    def own(self, runs):
        """OWNERS before a frame whose runs differ from the last's, or the first of a chunk."""
        if len(OBJECTS) > self.noted:
            self.noted = len(OBJECTS)
            self.note(json.dumps({"objects": OBJECTS}))
        if runs != self.runs or (runs and self.frames == self.chunk_first):
            start = len(self.out.parts)
            self.out.u8(cmv.OWNERS)
            self.out.u32(len(runs))
            for run in runs:
                for x in run:
                    self.out.u32(x)
            self.raw["owners"] += sum(len(p) for p in self.out.parts[start:])
            self.runs = runs

    def cameras(self, cameras):
        self.out.u32(len(cameras))
        for cid, w, h, cview, crecords in cameras:
            for x in (cid, w, h):
                self.out.u32(x)
            self.out.bytes_(cview)
            self.records(crecords, "records")

    @timed
    def stop(self, object, index, frame, view, records, cameras=()):
        """Frame `frame` with object `object` at its stop `index`: coded alone (no frame is its
        base, nor it any frame's). The real take has no stops."""
        records, runs = owners(records)
        cameras = [(c[0], c[1], c[2], c[3], owners(c[4])[0]) for c in cameras]
        self.own(runs)
        self.out.u8(cmv.STOP)
        for x in (object, index, frame):
            self.out.u32(x)
        start = len(self.out.parts)
        self.out.u8(cmv.ALONE)
        cmv.put_ints(self.out, cmv.ordered(np.frombuffer(view, "<f4").copy())[None])
        self.raw["stops"] += sum(len(p) for p in self.out.parts[start:])
        self.records(records, "stops")
        self.cameras(cameras)

    @timed
    def frame(self, view, records, repeat=1, cameras=()):
        self.roll()
        records, runs = owners(records)
        cameras = [(c[0], c[1], c[2], c[3], owners(c[4])[0]) for c in cameras]
        self.own(runs)
        if self.real:
            self.real.frame(view, records, repeat, list(cameras))
        self.out.u8(cmv.FRAME)
        self.out.u32(repeat)
        vq = cmv.ordered(np.frombuffer(view, "<f4").copy())[None]
        coding, r = cmv.code(vq, self.prev_view, self.prev_view2, False)
        start = len(self.out.parts)
        self.out.u8(coding)
        cmv.put_ints(self.out, r)
        self.raw["views"] += sum(len(p) for p in self.out.parts[start:])
        self.prev_view2, self.prev_view = self.prev_view, vq
        q = self.records(records, "records", self.prev_records, self.prev_records2)
        self.prev_records2, self.prev_records = self.prev_records, q
        self.cameras(cameras)
        self.frames += repeat

    def note(self, json_text):
        said = json.loads(json_text)
        if "play" in said:
            self.plays.append(said["play"])
        elif "section" in said:
            # as the player keeps them: the film begins with one, and a section with no frame
            # yet gives way to the next
            section = said["section"]
            if not self.sections:
                self.sections.append({"name": "unnamed", "start": 0.0})
            if self.sections[-1]["start"] >= section["start"]:
                self.sections.pop()
            self.sections.append(section)
        elif "captions" in said:
            self.captions = said["captions"]
        # (no roll: a note at the film's end stays in its last chunk, with frames)
        if self.real:
            self.real.note(json_text)
        self.out.u8(cmv.NOTE)
        self.out.bytes_(json_text.encode())
        self.raw["notes"] += len(json_text)

    def sound(self, file):
        self.sound_file = bytes(file)
        if self.real:
            self.real.sound(file)
        self.out.u8(cmv.SOUND)
        self.out.bytes_(file)
        self.raw["sound"] += len(file)

    def end(self, failed=False):
        if self.real:
            self.real.end(failed)
        self.out.u8(cmv.END)
        self.out.u8(int(failed))
        self.flush()
        EXPORTERS.append(self)

    def drain(self):
        return self.real.drain() if self.real else b""

    def slides(self) -> list[list]:
        """The film's slides, [start, end, title] (seconds): its sections if it has several,
        else none (a page steps through them, stopping at each one's end)."""
        if len(self.sections) < 2:
            return []
        duration = self.frames / S.fps
        ends = [s["start"] for s in self.sections[1:]] + [duration]
        return [[s["start"], end, s["name"]] for s, end in zip(self.sections, ends)]


# the scene being exported: its stops are drawn from its camera and mobjects
SCENE: list = []
o_section, o_close = film_module.Film.section, film_module.Film.close


def section_end(film) -> None:
    """As a section ends: its sliders' values and live objects (live.py's settle), then the stops of
    its values objects."""
    if film._recorder is None or not (SLIDERS or LIVES or STOPS):
        return
    scene, ex = SCENE[-1], film._recorder
    frame = film.frame_count - 1

    def update():
        for mob in scene.mobjects:
            mob.update(0)

    if any(not s["done"] for s in SLIDERS) or any(not o["done"] for o in LIVES):
        if frame < 0:
            raise ValueError("a live object's section has no frame")
        # the objects' records in the section's last frame: the film holds it back until the
        # next frame differs (it is not the recorder's yet)
        last = film._pending
        runs = owners(last[1])[1] if last is not None else ex.runs
        records = Counter()
        for _, n, oid in runs:
            records[oid] += n
        kept = keep([*scene.mobjects, *(s["tracker"] for s in SLIDERS)])
        try:
            settle(update, records, frame / S.fps)
        finally:
            for mob, state, subs in kept:  # the film goes on from the scene as it was
                mob.__dict__.clear()
                mob.__dict__.update(state)
                mob.submobjects = subs
    render_stops(film, scene, ex, frame, update)


def keep(mobjects) -> list[tuple]:
    """Every member of these mobjects' families with its attributes and submobjects as they
    are, to put back after the live checks: running the updaters at other values can leave a
    family larger (`become` aligns it to the largest it was), which the film's later frames
    would draw."""
    kept, seen = [], set()
    for root in mobjects:
        for mob in root.get_family():
            if id(mob) not in seen:
                seen.add(id(mob))
                kept.append((mob, dict(mob.__dict__), list(mob.submobjects)))
    return kept


def render_stops(film, scene, ex, frame, update) -> None:
    """The stops of the values objects tagged since the last section's end: the frame recorded
    last, again for each value (its tracker set to it, the scene's updaters run), then the
    tracker as it was. Their handles and time go into the objects' note, written again."""
    pending = [s for s in STOPS if "at" not in s["object"]]
    if not pending:
        return
    if frame < 0:
        raise ValueError("a values object's section has no frame for its stops")

    for s in pending:
        entry, tracker = s["object"], s["tracker"]
        was, handles = tracker.get_value(), []
        for k, value in enumerate(entry["values"]):
            tracker.set_value(value)
            update()
            view, records, cameras = film.feeder.frame(
                scene.camera, scene.display_list()
            )
            ex.stop(entry["id"], k, frame, view, records, cameras)
            handles.append(handle_at(s["handle"]))
        tracker.set_value(was)
        update()
        entry["handles"], entry["at"], entry["value"] = (
            handles,
            frame / S.fps,
            float(was),
        )
    ex.note(json.dumps({"objects": OBJECTS}))


def section(self, *a, **k):
    section_end(self)
    return o_section(self, *a, **k)


def close(self):
    section_end(self)
    return o_close(self)


def aac(wav: bytes) -> bytes:
    """A sound file as AAC in ADTS frames: what a page's audio element plays, and what an MP4's
    audio track holds once the frames' headers are dropped."""
    return subprocess.run(
        [
            "ffmpeg",
            "-loglevel",
            "error",
            "-i",
            "-",
            "-c:a",
            "aac",
            "-b:a",
            "128k",
            "-f",
            "adts",
            "-",
        ],
        input=wav,
        capture_output=True,
        check=True,
    ).stdout


REAL = _engine.Recorder
EXPORTERS: list[Exporter] = []


class Shim:
    Recorder = Exporter

    def __getattr__(self, name):
        return getattr(_engine, name)


def film_video(take: str) -> list[tuple[bytes, bytes, int, int]]:
    """The take drawn by ManimGX's headless player, every frame, as one H.264 segment a second."""
    replay = _engine.Replay(Path(take).read_bytes())
    w, h = replay.size
    chunks = []
    for first in range(0, replay.frames, S.fps):
        n = min(S.fps, replay.frames - first)
        frames = b"".join(
            np.frombuffer(replay.render(f), np.uint8)
            .reshape(h, w, 4)[..., :3]
            .tobytes()
            for f in range(first, first + n)
        )
        chunks.append(video_chunk(frames, w, h, first, n))
    return chunks


def video_chunk(rgb: bytes, w: int, h: int, first: int, n: int):
    """A video film's chunk: `n` frames from `first`, RGB rows from the top, as one H.264
    segment of its one track."""
    out = cmv.Out()
    out.u8(1)
    cmv.put_segment(out, 0, first, cmv.h264(rgb, w, h, "rgb24", S.crf, S.fps), [])
    return (b"", out.getvalue(), first, n)


def film(meta: dict, chunks, sound: bytes | None = None) -> bytes:
    """The film's bytes: its header, chunks and (a video film's) sound after them."""
    index, at = [], 0
    for draw, video, first, n in chunks:
        index.append((at, len(draw), len(video), first, n))
        at += len(draw) + len(video)
    meta = dict(meta, frames=sum(c[3] for c in chunks), chunks=len(chunks))
    if sound:
        meta["sound"] = {"offset": at, "bytes": len(sound), "type": "audio/aac"}
    return (
        cmv.header(meta, index)
        + b"".join(draw + video for draw, video, _, _ in chunks)
        + (sound or b"")
    )


def load_scene(path: Path, name: str | None, ce: bool) -> type:
    """The Scene class `name` of the file at `path` (its first if None)."""
    if ce:
        from . import ce as ce_shim

        ce_shim.install()
    sys.path[:0] = [str(path.parent), *(str(Path(p).resolve()) for p in S.paths)]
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
        if isinstance(v, type) and issubclass(v, m.Scene) and v.__module__ == "scene"
    ]
    if not scenes:
        raise ValueError(f"{path.name} defines no Scene")
    return scenes[0]


def configure(settings: Settings) -> None:
    """Set this run's settings, and put the exporter in ManimGX's place: a `Film` made after
    this records into an `Exporter` (EXPORTERS[-1] once it ends). Also what other exporters
    (cmv-manimgl) call before feeding ManimGX's film themselves."""
    global S, Q, Z
    S = settings
    Q = {
        "geometry": S.q_geometry,
        "surface": S.q_surface,
        "uv": 65536.0,
        "normals": 16384.0,
        "points": S.q_points,
        "rows": S.q_rows,
    }
    Z = zstandard.ZstdCompressor(level=S.level, threads=-1)
    config.pixel_width, config.pixel_height, config.frame_rate = (
        S.width,
        S.height,
        S.fps,
    )
    feed.Feeder.make_record, feed.Feeder.mesh = make_record, mesh
    film_module.Film.section, film_module.Film.close = section, close
    film_module._engine = Shim()
    OBJECTS.clear()
    STOPS.clear()
    VIEW["marked"] = False
    SLIDERS.clear()
    LIVES.clear()


def notes(ex: Exporter) -> dict:
    """What both forms' headers say beside the film: its slides and captions."""
    return {
        "slides": ex.slides(),
        "captions": [[c["start"], c["end"], c["text"]] for c in ex.captions],
    }


def drawn_film(ex: Exporter, scene: str, said: dict) -> bytes:
    """The drawn form of what `ex` recorded."""
    engine = {
        "name": "manimgx",
        "version": importlib.metadata.version("manimgx"),
        "take": cmv.TAKE_VERSION,
    }
    tracks = [{"width": v.w, "height": v.h, "alpha": True} for v in ex.video_list]
    meta = dict(
        ex.meta, form="drawn", scene=scene, tracks=tracks, q=Q, engine=engine, **said
    )
    if OBJECTS:
        meta["objects"] = OBJECTS
    meta.update(live_header(said["slides"]))
    try:
        cmv.check_live(meta)
    except cmv.Invalid as e:
        raise ValueError(f"the film's live objects: {e}") from None
    return film(meta, ex.chunks)


def export(
    scene: str,
    out: str,
    name: str | None = None,
    ce: bool = False,
    settings: Settings | None = None,
) -> dict:
    """Run the scene and write its film to `out`. Returns what was written: the form, both
    forms' sizes (auto), the drawn form's bytes by part, times. Runs once per process: ManimGX's
    recorder and feeder are replaced for good."""
    configure(settings or Settings())
    src, out_path = Path(scene).resolve(), Path(out).resolve()
    with tempfile.TemporaryDirectory() as tmp:
        take = str(Path(S.take).resolve()) if S.take else str(Path(tmp) / "scene.take")
        kind = load_scene(src, name, ce)
        t0 = time.perf_counter()
        with open(take, "wb") as f:
            SCENE.append(kind())
            SCENE[-1].render(take=f.write)
        render_s = time.perf_counter() - t0
        ex = EXPORTERS[-1]
        forms, video_s = {}, None
        said = notes(ex)
        if S.form in ("drawn", "auto"):
            forms["drawn"] = drawn_film(ex, kind.__name__, said)
        if S.form == "video" or (S.form == "auto" and not (OBJECTS or VIEW["marked"])):
            t1 = time.perf_counter()
            tracks = [{"width": S.width, "height": S.height, "alpha": False}]
            forms["video"] = film(
                dict(
                    ex.meta, form="video", scene=kind.__name__, tracks=tracks, **said
                ),
                film_video(take),
                aac(ex.sound_file) if ex.sound_file else None,
            )
            video_s = time.perf_counter() - t1
        take_mb = Path(take).stat().st_size / 1e6
    form = min(forms, key=lambda k: len(forms[k]))
    out_path.write_bytes(forms[form])
    draw_bytes = sum(len(c[0]) for c in ex.chunks)
    raw_total = sum(ex.raw.values()) or 1
    return {
        "scene": kind.__name__,
        "frames": ex.frames,
        "seconds": round(ex.frames / S.fps, 1),
        "form": form,
        "MB": round(len(forms[form]) / 1e6, 3),
        **{f"{k}_MB": round(len(v) / 1e6, 3) for k, v in forms.items()},
        "drawn_parts_MB": {
            k: round(draw_bytes * v / raw_total / 1e6, 3)
            for k, v in ex.raw.most_common()
        },
        "drawn_image_tracks_MB": round(sum(len(c[1]) for c in ex.chunks) / 1e6, 3),
        "take_MB": round(take_mb, 2),
        "render_s": round(render_s, 2),
        "encode_s": round(ex.encode_s, 2),
        "video_s": round(video_s, 2) if video_s else None,
    }
