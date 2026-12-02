"""CMV, a container for ManimGX films that a page plays without running the scene.

A film takes one of two forms, chosen per scene when it is exported (header "form"):

    drawn   what the engine was asked to draw: shapes, surfaces, point clouds, colour rows and
            images uploaded once, then per frame a view and its records. ManimGX's own player
            draws them (WebGPU). Images that change every frame ride along as video tracks.
    video   the film already drawn: every frame as H.264, the whole picture (one track). A video
            decoder shows it; nothing is drawn.

File layout (little-endian), the same for both forms:

    "CMV0" | header length u32 | header JSON | chunk index | chunk 0 | chunk 1 | … | sound
    chunk index: per chunk, offset u64, draw bytes u32, video bytes u32, first frame u32, frames u32
    chunk:       one second of film, everything that second needs:
                   draw part   one zstd frame of messages (drawn form only; 0 bytes in video form)
                   video part  segments count u8, then per segment: track u32, first frame of
                               the track u32, frames n u32, n colour frame sizes u32, n alpha frame
                               sizes u32 (tracks with alpha), then the colour frames, then the
                               alpha frames. Frames are H.264 access units (Annex-B, no B-frames),
                               the first a keyframe, so each segment decodes on its own.

Header JSON: "cmv" (this format's version, 1), "form", "width", "height", "fps", "frames",
"chunks", "tracks" (per video track: width, height, alpha), "scene"; a drawn film also has "q"
(the quantization steps) and "engine" ({"name": "manimgx", "version", "take"}: the ManimGX player
that draws it and its take format's version).

Both forms' headers may say what a page draws beside the film (a drawn film's notes say it
too): "slides", [[start, end, title], …] in seconds (its sections, if it has several), and
"captions", [[start, end, text], …]. A video film with sound has "sound": {"offset", "bytes",
"type": "audio/aac"}: its soundtrack as AAC in ADTS frames, `bytes` long, `offset` bytes from
the first chunk's start (just after the last chunk; the file ends with it). A drawn film's sound
is in its draw messages (SOUND).

A player can fetch any chunk by its byte range and play from there (drawn form: from the chunk
before it, since arrays are coded against the previous second's).

Draw messages: an op (u8), then its fields. Arrays are integer lanes (x's, then y's, …): floats
quantized (each kind at its own step, in the header) and coded against the array the same object
drew last (its base), whichever is smallest of

    ALONE   the array (points: each against the one before it)
    FIRST   minus the base
    SECOND  minus the straight-line prediction from the base and the base's base
    TAIL    the base is its start; only the rest is stored

A base is only an array written in the same chunk or the one before, so a reader holds about two
seconds of arrays. Colour rows that repeat in place (a lattice cell's row on each of its refined
vertices) are stored once per cell with their repeat count. Records (a frame's objects) and views
are stored losslessly: float32 bit patterns made order-preserving integers, minus the last
frame's. Surfaces are stored as their sample grids and refined again by the reader, exactly as
ManimGX's feeder refines them. A VIDEO_FRAME message stands where an image upload would be and
names its track and frame; the pixels are in the same chunk's video part.

Interactive objects (drawn form only): objects the scene tagged (`interactive`) that a viewer may
move, turn or scale while the film is paused. A NOTE {"objects": [{"id", "label", "move",
"rotate", "scale"}, …]} lists them (again, whole, when one is added). OWNERS names the records
that make each in the frames after it, until the next OWNERS: runs count u32, then per run its
first record u32, its records u32 and its object's id u32. It is written before a frame whose
runs differ from the frame before's, and before the first frame of every chunk that has any, so
a chunk reads on its own. A film without interactive objects has neither.

A values object (`interactive(tracker, values=[…], handle=…)`) is dragged between stops: frames
outside the film's time, the frame its section ended on drawn again with the tracker at each
value. STOP is one: its object's id u32, the stop's index u32, the frame it stands for u32, then
a FRAME's fields after its repeat count, coded alone (view: coding u8, always ALONE, and ints;
records likewise; cameras as a FRAME's). It is no frame's base, nor is any frame its. The OWNERS
before it name its records. The objects' note, written again after them, gives each values
object its "values", "handles" ([x, y, z] per stop: where its viewer grabs it), "at" (the
time of the frame they stand for, seconds) and "value" (the tracker's value in that frame).

Points in the objects' note are in scene units, [x, y, z]: "pivot", "target", "along" (a
polyline), "handles"; "within" is a rectangle [x0, y0, x1, y1]; "snap" is in scene units, "step"
in degrees, "tolerance" a distance in scene units; "followers" are object ids, each of whose
objects "follows" its leader.

Live objects (drawn form only): objects the page recomputes as its viewer drags a slider, from
expression trees, while the film is paused (`slider`, `live`). The header lists the film's
tagged objects as the objects' note last had them, "objects": [{"id", …}, …], and has:

    "sliders": [{"name", "label", "min", "max", "value", "digits", "section"?}, …]
        name    the variable trees use: ^[a-z][a-z0-9_]{0,15}$, not x, y, t, pi, e, an op or a function
        label   what the viewer sees (at most 40 characters)
        min < max, finite; value in [min, max]: the slider's value in the frame where the film
                stops for it (its section's last), where every live object is drawn as the film
                holds it
        digits  0–6, the decimals the value shows with
        section the slide (index into "slides") it belongs to; absent: every slide
      at most 8, names unique
    "live": [{"object", "part", "kind", "map", …}, …]
        object  a tagged object's id (in "objects"); part: which of its records (default 0); an
                (object, part) at most once
        hide    (optional) its other records, which the page hides while the live path shows
                (a Riemann group's other rectangles): at most 1000 unique indexes, not part
        map     [ax, bx, cx, ay, by, cy]: the axes' affine map from math to scene units,
                X = ax*x + bx*y + cx, Y = ay*x + by*y + cy, Z = 0
        kind    point    "at": [x tree, y tree]; the page moves the object by its change
                graph    "y" tree in x over "x": [lo, hi], "samples" (2–10000)
                curve    "xy": [x tree, y tree] in t over "t": [lo, hi], "samples"
                area     between y = "y" and 0 over "x": [lo, hi], "samples"
                riemann  "n" tree (sliders only; floored, clamped to 1–1000) rectangles over
                         "x": [lo, hi], each "rule" (left, right, mid) high, of the "y" tree
                implicit "f" tree in x, y: F = 0 over "x", "y" ranges, "grid" [nx, ny] fine
                         cells (2–200 each, 20000 in all)
                field    "uv" [u, v trees] in x, y; "x", "y"; "arrows" [nx, ny] (1–30, both
                         ends); "length" tree in r; "tip", "width" (scene units, 0 < · ≤ 10)
                stream   "uv"; "x", "y" and "lines" [nx, ny] (60 in all): the starts; "dt" > 0,
                         "steps" (1–200) Euler steps, stopping outside "box" [x0, x1, y0, y1]
                surface  "z" tree in x, y over "x", "y"; "grid" [nx, ny] cells (1–100 each);
                         optional "colormap" [lo, hi]; a 3D map
                surface_uv "xyz" [3 trees] in u, v over "u", "v"; "grid"; "colormap"; 3D map
        a surface's map is 12 numbers [ax, bx, cx, dx, ay, …, dz]: X = ax*x + bx*y + cx*z + dx;
                style    no map; only "style": a part's style alone (sliders only)
                number   no map, scene units: "value" tree in the sliders and the "from" names
                         ({name: {"object", "part", "output": area|sum|x|y}}, at most 4,
                         another live object's); "digits" (0–6), "sign", "commas" (Python's
                         format); "gap"; "anchor" [x, y] its box's "edge" [-1|0|1, -1|0|1]
                         point; "glyphs" {char: {"box": [w, h], "points": [x, y, …] from the
                         box's lower left, 4 per cubic (1–256 cubics), "subpaths": [first, end,
                         closed, …] (1–64)}} for 0–9 and -, and . , + as it needs them
                lsystem  "axiom" and "rules" ({letter: body}, up to 16): letters and + - [ ] |,
                         1–64 and 0–64 of them, brackets closed; "depth" tree (sliders;
                         floored, kept to 0–"max_depth", 0–12); "angle", "step",
                         "heading" and "start" [x, y] trees in d and the sliders; it may grow
                         to no more than 200000 letters or 20000 steps (F, G) by max_depth
                ifs      "maps" (1–8, each [a, b, c, d, e, f] trees), "weights" (a tree each),
                         "points" (1–100000), "skip" (0–1000), "seed" (0–2^32-1): the
                         chaos game, mulberry32 from the seed (FORMAT.md, addendum 3)
        a surface's map is 12 numbers [ax, bx, cx, dx, ay, …, dz]: X = ax*x + bx*y + cx*z + dx;
        a slider may not be named as its object's own r (field) or u, v (surface_uv)
        style   (optional, any kind) "fill", "stroke": [r, g, b trees] in 0–1 or
                {"stops": 2–16 [r, g, b], "t" tree, "mix": oklab|srgb}; "fill_opacity",
                "stroke_opacity" trees (0–1); "stroke_width" tree (sliders only); a riemann's
                trees may read i, n, x, y, a field's i, n, x, y, r (then no slider is named i
                or n); a colormapped surface takes no fill or stroke
      at most 64
    A tree is a finite number, a name (its kind's variable, a slider's name, pi or e) or
    [op, …args]: + and * with 2 or more args, - / ^ with 2, neg with 1, or a function: sin cos
    tan asin acos atan sinh cosh tanh exp ln log (base 10) sqrt abs floor ceil sign with 1,
    atan2 pow min max with 2. At most 512 nodes (each number, name and array) and 32 deep (a
    leaf is 1 deep); the sliders' and live objects' JSON together at most 32 KiB, as JavaScript's
    JSON.stringify writes it (UTF-8 bytes), numbers' glyphs apart (at most 64 KiB together). A
    slider's name is none of the ops' or functions'. One slider move evaluates at most 4,000,000
    tree nodes over every live object, counted at worst (`live_work`: each tree's nodes times
    its kind's evaluations, an implicit curve's fine cells times 5, a Riemann sum's 1000
    rectangles; a style's trees once per element).
"""

import json
import math
import re
import struct
import subprocess
from decimal import Decimal

import numpy as np

MAGIC = b"CMV0"

# ops
(
    PATH,
    POINTS,
    MESH,
    GRID,
    ROWS,
    TEXTURE,
    GROW,
    FRAME,
    NOTE,
    SOUND,
    ENVIRONMENT,
    VIDEO_FRAME,
    END,
    OWNERS,
    STOP,
) = range(1, 16)
# codings
ALONE, FIRST, SECOND, TAIL, RAW = range(5)

VERSION = 1  # the "cmv" header field
TAKE_VERSION = 1  # ManimGX's take format, which a drawn film's player is fed
RECORD_BYTES = 336
KEY_FIELDS = 7  # u64 keys at the start of a record (then flags u64, then 68 float32)


# ── small writers / readers ─────────────────────────────────────────────────────────────────
class Out:
    def __init__(self):
        self.parts: list[bytes] = []

    def u8(self, v):
        self.parts.append(struct.pack("<B", v))

    def u32(self, v):
        self.parts.append(struct.pack("<I", v))

    def f32s(self, vs):
        self.parts.append(struct.pack(f"<{len(vs)}f", *vs))

    def bytes_(self, b: bytes):
        self.u32(len(b))
        self.parts.append(bytes(b))

    def raw(self, b: bytes):
        self.parts.append(bytes(b))

    def getvalue(self) -> bytes:
        return b"".join(self.parts)


class In:
    def __init__(self, data: bytes):
        self.data, self.at = memoryview(data), 0

    def u8(self):
        v = self.data[self.at]
        self.at += 1
        return v

    def u32(self):
        v = struct.unpack_from("<I", self.data, self.at)[0]
        self.at += 4
        return v

    def f32s(self, n):
        v = struct.unpack_from(f"<{n}f", self.data, self.at)
        self.at += 4 * n
        return v

    def take(self, n) -> memoryview:
        if self.at + n > len(self.data):
            raise IndexError("a field runs past the end")
        v = self.data[self.at : self.at + n]
        self.at += n
        return v

    def bytes_(self) -> memoryview:
        return self.take(self.u32())

    def done(self) -> bool:
        return self.at >= len(self.data)


# ── integer arrays against their bases ──────────────────────────────────────────────────────
def code(
    q: np.ndarray, base: np.ndarray | None, base2: np.ndarray | None, points: bool
) -> tuple[int, np.ndarray]:
    """(coding, residual) for integer array q (n × lanes) against its bases."""
    options = [
        (
            ALONE,
            np.diff(q, axis=0, prepend=np.zeros((1, q.shape[1]), q.dtype))
            if points and len(q)
            else q,
        )
    ]
    if base is not None and base.shape[1] == q.shape[1]:
        if base.shape[0] == q.shape[0]:
            options.append((FIRST, q - base))
            if base2 is not None and base2.shape == q.shape:
                options.append((SECOND, q - 2 * base + base2))
        elif 0 < base.shape[0] < q.shape[0] and np.array_equal(
            q[: base.shape[0]], base
        ):
            rest = q[base.shape[0] :]
            start = base[-1:] if points else np.zeros((1, q.shape[1]), q.dtype)
            options.append(
                (TAIL, np.diff(rest, axis=0, prepend=start) if points else rest)
            )
    fits = [o for o in options if o[0] == ALONE or np.abs(o[1]).max(initial=0) < 2**31]
    return min(fits, key=lambda o: int(np.abs(o[1]).sum()))


def uncode(
    coding: int,
    r: np.ndarray,
    base: np.ndarray | None,
    base2: np.ndarray | None,
    points: bool,
) -> np.ndarray:
    if coding == ALONE:
        return np.cumsum(r, axis=0) if points else r
    if coding == FIRST:
        return base + r
    if coding == SECOND:
        return r + 2 * base - base2
    if coding == TAIL:
        rest = (np.cumsum(r, axis=0) + base[-1:]) if points else r
        return np.concatenate([base, rest])
    raise ValueError(coding)


def put_ints(out: Out, a: np.ndarray):
    """Lanes of an int64 array as int32 (callers keep values in range)."""
    out.u32(a.shape[0])
    out.u8(a.shape[1])
    out.raw(np.ascontiguousarray(a.T).astype("<i4").tobytes())


def get_ints(inp: In) -> np.ndarray:
    n, lanes = inp.u32(), inp.u8()
    return (
        np.frombuffer(inp.take(4 * n * lanes), "<i4")
        .reshape(lanes, n)
        .T.astype(np.int64)
    )


# ── float32 bit patterns as order-preserving integers (lossless) ────────────────────────────
def ordered(f32: np.ndarray) -> np.ndarray:
    i = f32.view("<i4").astype(np.int64)
    return np.where(i < 0, -(i & 0x7FFFFFFF) - 1, i)


def unordered(o: np.ndarray) -> np.ndarray:
    i = np.where(o < 0, -(o + 1) | np.int64(-0x80000000), o)
    return (i & 0xFFFFFFFF).astype("<u4").view("<f4")


def forget(arrays: dict, parent: dict, written: dict, chunk: int) -> None:
    """Before chunk `chunk`: only arrays written in it or the one before stay bases, so a reader
    holds about two seconds of arrays, however long the film."""
    for ref in [r for r, c in written.items() if c < chunk - 1]:
        arrays.pop(ref, None)
        parent.pop(ref, None)
        del written[ref]


def header(meta: dict, chunks: list[tuple[int, int, int, int, int]]) -> bytes:
    h = json.dumps(meta, separators=(",", ":")).encode()
    index = b"".join(struct.pack(INDEX, *c) for c in chunks)
    return MAGIC + struct.pack("<I", len(h)) + h + index


def read_header(data: bytes) -> tuple[dict, list[tuple[int, int, int, int, int]], int]:
    """(meta, chunks as (offset, draw bytes, video bytes, first frame, frames), body offset)."""
    assert data[:4] == MAGIC, "not a CMV file"
    n = struct.unpack_from("<I", data, 4)[0]
    meta = json.loads(data[8 : 8 + n])
    at, size = 8 + n, struct.calcsize(INDEX)
    chunks = [
        struct.unpack_from(INDEX, data, at + size * i) for i in range(meta["chunks"])
    ]
    return meta, chunks, at + size * meta["chunks"]


INDEX = "<QIIII"


# ── video segments ──────────────────────────────────────────────────────────────────────────
AUD = re.compile(rb"\x00\x00\x01\x09")  # an access unit delimiter starts each frame


def h264(
    frames: bytes, w: int, h: int, pix_fmt: str, crf: int, fps: int
) -> list[bytes]:
    """Raw frames (rgb24 or gray) as H.264, one access unit per frame, the first a keyframe."""
    out = subprocess.run(
        [
            "ffmpeg",
            "-loglevel",
            "error",
            "-f",
            "rawvideo",
            "-pix_fmt",
            pix_fmt,
            "-s",
            f"{w}x{h}",
            "-r",
            str(fps),
            "-i",
            "-",
            "-c:v",
            "libx264",
            "-preset",
            "medium",
            "-crf",
            str(crf),
            "-pix_fmt",
            "yuv420p",
            "-bf",
            "0",
            "-x264-params",
            "aud=1",
            "-f",
            "h264",
            "-",
        ],
        input=frames,
        capture_output=True,
        check=True,
    ).stdout
    starts = [
        m.start() - (1 if m.start() > 0 and out[m.start() - 1] == 0 else 0)
        for m in AUD.finditer(out)
    ]
    units = [out[a:b] for a, b in zip(starts, starts[1:] + [len(out)])]
    assert len(units) == len(frames) // (w * h * (3 if pix_fmt == "rgb24" else 1)), (
        "one access unit per frame"
    )
    return units


def put_segment(
    out: Out, track: int, first: int, colour: list[bytes], alpha: list[bytes]
):
    for x in (track, first, len(colour)):
        out.u32(x)
    for unit in colour + alpha:
        out.u32(len(unit))
    out.raw(b"".join(colour + alpha))


def get_segments(
    data: bytes, tracks: list[dict]
) -> list[tuple[int, int, list[bytes], list[bytes]]]:
    """A chunk's video part: (track, first frame, colour units, alpha units) per segment."""
    if not data:
        return []
    inp, segments = In(data), []
    for _ in range(inp.u8()):
        track, first, n = inp.u32(), inp.u32(), inp.u32()
        sizes = [inp.u32() for _ in range(n * (2 if tracks[track]["alpha"] else 1))]
        units = [bytes(inp.take(k)) for k in sizes]
        segments.append((track, first, units[:n], units[n:]))
    return segments


def decode_h264(units: list[bytes], w: int, h: int, gray: bool) -> np.ndarray:
    """Access units back to frames (n × h × w × 3, or × 1 for gray)."""
    c = 1 if gray else 3
    out = subprocess.run(
        [
            "ffmpeg",
            "-loglevel",
            "error",
            "-f",
            "h264",
            "-i",
            "-",
            "-f",
            "rawvideo",
            "-pix_fmt",
            "gray" if gray else "rgb24",
            "-",
        ],
        input=b"".join(units),
        capture_output=True,
        check=True,
    ).stdout
    return np.frombuffer(out, np.uint8).reshape(-1, h, w, c)


# ── validation: the structure a server checks before it stores a film ───────────────────────
# Fast: the header, the index and each chunk's part headers are read; nothing is decompressed or
# decoded. Capy's server checks an upload by the same rules.
LIMITS = {
    # 1080p either way round: the long side at most 1920, the short at most 1080
    "long_side": 1920,
    "short_side": 1080,
    "fps": 60,
    "tracks": 16,
    "header": 1 << 16,
    "draw_content": 64 << 20,
}
ZSTD_MAGIC = b"\x28\xb5\x2f\xfd"


class Invalid(ValueError):
    pass


def fits(width, height) -> bool:
    """Whether a film or track size is within LIMITS (at least 16 px a side)."""
    sides = (width, height)
    return (
        all(isinstance(x, int) and not isinstance(x, bool) for x in sides)
        and min(sides) >= 16
        and max(sides) <= LIMITS["long_side"]
        and min(sides) <= LIMITS["short_side"]
    )


def _zstd_content_size(frame: bytes) -> int:
    """A zstd frame's declared content size (the encoder writes it), from its frame header."""
    if frame[:4] != ZSTD_MAGIC or len(frame) < 6:
        raise Invalid("a draw part is not a zstd frame")
    fhd = frame[4]
    fcs_flag, single, dict_flag = fhd >> 6, (fhd >> 5) & 1, fhd & 3
    at = 5 + (0 if single else 1) + (0, 1, 2, 4)[dict_flag]
    size = (1 if single else 0, 2, 4, 8)[fcs_flag]
    if size == 0:
        raise Invalid("a draw part does not declare its size")
    if len(frame) < at + size:
        raise Invalid("a draw part ends inside its header")
    value = int.from_bytes(frame[at : at + size], "little")
    return value + 256 if size == 2 else value


def _keyframe(unit: bytes) -> bool:
    """Whether an Annex-B access unit holds an IDR slice (NAL type 5)."""
    for m in re.finditer(rb"\x00\x00\x01", unit):
        if m.end() < len(unit) and unit[m.end()] & 31 == 5:
            return True
    return False


def validate(data: bytes) -> dict:
    """The film's header if its structure holds; Invalid (with the reason) if not."""
    if data[:4] != MAGIC or len(data) < 8:
        raise Invalid("not a CMV film")
    n = struct.unpack_from("<I", data, 4)[0]
    if n > LIMITS["header"] or 8 + n > len(data):
        raise Invalid("the header is too long")
    try:
        meta = json.loads(data[8 : 8 + n])
    except (ValueError, RecursionError) as e:
        raise Invalid("the header is not JSON") from e
    if not isinstance(meta, dict) or meta.get("cmv") != VERSION:
        raise Invalid("not a CMV version this reads")
    form = meta.get("form")
    if form not in ("drawn", "video"):
        raise Invalid("the form is neither drawn nor video")
    num = lambda k, lo, hi: (
        isinstance(meta.get(k), (int, float))
        and not isinstance(meta.get(k), bool)
        and lo <= meta[k] <= hi
    )
    if not (
        fits(meta.get("width"), meta.get("height")) and num("fps", 1, LIMITS["fps"])
    ):
        raise Invalid("the size or frame rate is out of range")
    if not (
        isinstance(meta.get("frames"), int)
        and meta["frames"] >= 1
        and isinstance(meta.get("chunks"), int)
        and meta["chunks"] >= 1
    ):
        raise Invalid("no frames or no chunks")
    tracks = meta.get("tracks")
    if not isinstance(tracks, list) or len(tracks) > LIMITS["tracks"]:
        raise Invalid("the tracks are not a list")
    for t in tracks:
        if not (
            isinstance(t, dict)
            and isinstance(t.get("alpha"), bool)
            and fits(t.get("width"), t.get("height"))
        ):
            raise Invalid("a track's size is out of range")
    if form == "drawn":
        engine = meta.get("engine")
        if not (
            isinstance(engine, dict)
            and engine.get("name") == "manimgx"
            and engine.get("take") == TAKE_VERSION
        ):
            raise Invalid("a drawn film for a player this doesn't have")
        if not (
            isinstance(meta.get("q"), dict)
            and all(isinstance(v, (int, float)) and v > 0 for v in meta["q"].values())
        ):
            raise Invalid("the quantization steps are missing")
    elif len(tracks) != 1 or tracks[0]["alpha"]:
        raise Invalid("a video film has one track, without alpha")
    size = struct.calcsize(INDEX)
    body = 8 + n + size * meta["chunks"]
    if body > len(data):
        raise Invalid("the chunk index is cut short")
    at = frame = 0
    for i in range(meta["chunks"]):
        offset, draw, video, first, frames = struct.unpack_from(
            INDEX, data, 8 + n + size * i
        )
        if offset != at or first != frame or frames < 1:
            raise Invalid(f"chunk {i} is out of place")
        if (form == "video") != (draw == 0):
            raise Invalid(f"chunk {i}'s draw part doesn't match the form")
        start = body + offset
        if start + draw + video > len(data):
            raise Invalid(f"chunk {i} runs past the end")
        if (
            draw
            and _zstd_content_size(data[start : start + 18]) > LIMITS["draw_content"]
        ):
            raise Invalid(f"chunk {i}'s draw part is too large")
        if video:
            _check_video(
                data[start + draw : start + draw + video],
                tracks,
                form,
                first,
                frames,
                i,
            )
        elif form == "video":
            raise Invalid(f"chunk {i} has no video")
        at, frame = at + draw + video, frame + frames
    sound = meta.get("sound")
    end = at
    if sound is not None:
        if not (
            form == "video"
            and isinstance(sound, dict)
            and sound.get("type") == "audio/aac"
            and sound.get("offset") == at
            and isinstance(sound.get("bytes"), int)
            and sound["bytes"] > 0
        ):
            raise Invalid("a video film's sound follows its last chunk")
        end += sound["bytes"]
    if body + end != len(data) or frame != meta["frames"]:
        raise Invalid("the chunks don't add up to the film")
    for key in ("slides", "captions"):
        rows = meta.get(key, [])
        if not isinstance(rows, list) or not all(
            isinstance(r, list)
            and len(r) == 3
            and all(
                isinstance(x, (int, float)) and not isinstance(x, bool) for x in r[:2]
            )
            and isinstance(r[2], str)
            for r in rows
        ):
            raise Invalid(f"the {key} are not [start, end, text] rows")
    check_live(meta)
    return meta


def _check_video(
    part: bytes, tracks: list, form: str, first: int, frames: int, chunk: int
):
    try:
        segments = get_segments(part, tracks)
    except (IndexError, struct.error) as e:
        raise Invalid(f"chunk {chunk}'s video part is malformed") from e
    used = 1 + sum(
        12 + 4 * (len(c) + len(a)) + sum(map(len, c)) + sum(map(len, a))
        for _, _, c, a in segments
    )
    if used != len(part) or not segments:
        raise Invalid(f"chunk {chunk}'s video part doesn't add up")
    for track, start, colour, alpha in segments:
        if (
            not colour
            or not all(colour)
            or not _keyframe(colour[0])
            or (alpha and not _keyframe(alpha[0]))
        ):
            raise Invalid(
                f"chunk {chunk} has a video segment that doesn't start with a keyframe"
            )
        if form == "video" and (
            len(segments) != 1 or start != first or len(colour) != frames
        ):
            raise Invalid(f"chunk {chunk}'s video doesn't cover its frames")


# ── live objects: the header's "sliders" and "live" ─────────────────────────────────────────
LIVE = {
    "sliders": 8,
    "live": 64,
    "hide": 1000,
    "nodes": 512,
    "depth": 32,
    "json": 32 << 10,
    # rungs 4 and 5 (pending Epo's sign-off): an implicit curve's fine cells, a field's
    # arrows, streamlines and their steps, a surface's cells, an arrow's tip and width
    "implicit_cells": 200,
    "implicit_grid": 20000,
    "arrows": 30,
    "lines": 60,
    "steps": 200,
    "surface_cells": 100,
    "arrow_size": 10,
    # addendum 2 (pending Epo's sign-off): a gradient's stops, a number's from-names, a
    # glyph's cubics and subpaths, every number's glyphs as JSON (apart from "json"), a
    # glyph's box and points and a number's gap (scene units), its anchor (Capy's FAR)
    "stops": 16,
    "from": 4,
    "glyph_cubics": 256,
    "glyph_subpaths": 64,
    "glyph_json": 64 << 10,
    "glyph_size": 10,
    "anchor": 100,
    # one slider move's worst case over every live object, in tree nodes evaluated
    # (live_work; Epo 2026-12-01), and an implicit curve's evaluations per fine cell
    # counted (Epo 2026-12-01, x5: its worst is 10, its corner, four halvings on two
    # crossed edges and a saddle's middle, but the busiest curve measured took 4.7)
    "work": 4_000_000,
    "implicit_evaluations": 5,
    # addendum 3, designs (pending Epo's sign-off): an L-system's rules, the letters of its
    # axiom and of each rule, its deepest depth, the string and the drawn steps it may grow
    # to at any depth up to that; an IFS's maps, its points and the iterations it skips
    "rules": 16,
    "symbols": 64,
    "max_depth": 12,
    "lsystem_length": 200_000,
    "lsystem_steps": 20_000,
    "maps": 8,
    "ifs_points": 100_000,
    "ifs_skip": 1000,
    # one chaos-game iteration's share of the per-move budget, in tree nodes
    "ifs_iteration": 4,
    # addendum 4, fractals (pending Epo's sign-off): an iterating kernel's iterations, the
    # colours a fractal mixes, a Newton polynomial's coefficients (degree 2-8), an escape
    # kernel's power
    "iterations": 2000,
    "colors": 16,
    "coefficients": 9,
    "power": 8,
    # addendum 5, iterate fractals (Epo 2026-12-03, D1 and D3; the rest pending his
    # sign-off): a complex tree's nodes, a power's exponent, the escape radius, the
    # convergence ε, and the settle draw's GPU work per pixel (iterations × (the step's
    # cost + one iteration's own), Capy's bench/manim/reports/2026-12-03-iterate-gpu-cost.md)
    "complex_nodes": 64,
    "exponent": 16,
    "escape": 1e4,
    "converge": (1e-10, 1e-2),
    "gpu_work": 160_000,
    "loop_cost": 25,
}
NAME = re.compile(r"[a-z][a-z0-9_]{0,15}")
# Capy's graph CALLS: name -> arguments
FUNCTIONS = {
    **dict.fromkeys(
        (
            "sin",
            "cos",
            "tan",
            "asin",
            "acos",
            "atan",
            "sinh",
            "cosh",
            "tanh",
            "exp",
            "ln",
        ),
        1,
    ),
    **dict.fromkeys(("log", "sqrt", "abs", "floor", "ceil", "sign"), 1),
    **dict.fromkeys(("atan2", "pow", "min", "max"), 2),
}
OPERATORS = ("+", "-", "*", "/", "^", "neg")
CONSTANTS = ("pi", "e")
# names a slider may not take (as Capy's reader and server): variables, constants and ops
RESERVED = {"x", "y", "t", *CONSTANTS, *OPERATORS, *FUNCTIONS}
# each kind's own variables (its point "at" and a riemann's "n" have none; a field's
# "length" has r)
VARIABLES = {
    "point": (),
    "graph": ("x",),
    "curve": ("t",),
    "area": ("x",),
    "riemann": ("x",),
    "implicit": ("x", "y"),
    "field": ("x", "y"),
    "stream": ("x", "y"),
    "surface": ("x", "y"),
    "surface_uv": ("u", "v"),
    "style": (),
    "number": (),
    "lsystem": ("d",),
    "ifs": (),
    "fractal": ("x", "y"),  # a field kernel's f reads them
}
SURFACES = ("surface", "surface_uv")
# a styled kind's element variables: a style tree that reads one is per element (a Riemann
# rectangle's index, count, sample x and value; a field arrow's index, count, start and
# vector length)
ELEMENTS = {"riemann": ("i", "n", "x", "y"), "field": ("i", "n", "x", "y", "r")}
MIXES = ("oklab", "srgb")
OUTPUTS = {"area": ("area",), "riemann": ("sum",), "point": ("x", "y")}
GLYPHS = "0123456789.-,+"
RUNG4 = ("implicit", "field", "stream", *SURFACES)
DESIGNS = ("lsystem", "ifs")
KERNELS = ("mandelbrot", "julia", "newton", "field", "iterate")
# an iterate fractal's complex functions (no ln, sqrt, arg or real powers: their branch cuts
# land differently in f32 and f64), its own names, and each op's GPU cost in complex adds
COMPLEX_FUNCTIONS = dict.fromkeys(
    ("re", "im", "conj", "abs", "exp", "sin", "cos", "sinh", "cosh"), 1
)
COMPLEX_NAMES = ("z", "c", "p", "w", "i")
COMPLEX_COST = {"*": 2, "/": 4, "exp": 11, "sin": 16, "cos": 16, "sinh": 16, "cosh": 16}
UNMAPPED = ("style", "number", "fractal")  # kinds in scene units, without a map
# an L-system's letters: A-Z and a-z, and the turtle's + - [ ] |; F and G draw a step
LETTERS = re.compile(r"[A-Za-z+\-\[\]|]*")
DRAWS = "FG"
SATURATED = 1e15  # counts past every cap stop growing here (exact in a double)
RULES = ("left", "right", "mid")


def _number(v) -> bool:
    if isinstance(v, bool) or not isinstance(v, (int, float)):
        return False
    try:
        return math.isfinite(v)
    except OverflowError:  # an int past a double's range
        return False


def _integer(v, lo: float, hi: float) -> bool:
    """A whole number in [lo, hi], as JSON has it (1.0 is one, as JavaScript and Go read it)."""
    return _number(v) and float(v).is_integer() and lo <= v <= hi


def js_number(v) -> str:
    """A finite number as JavaScript's JSON.stringify writes it."""
    v = float(v)  # (an int too: JavaScript reads it as a double)
    if v == 0:
        return "0"
    if v.is_integer() and abs(v) < 1e21:
        return str(int(v))
    sign, digits, exp = Decimal(repr(v)).normalize().as_tuple()
    d, k = "".join(map(str, digits)), len(digits)
    n = exp + k  # where the decimal point falls in the digits
    out = (
        d + "0" * (n - k)
        if k <= n <= 21
        else d[:n] + "." + d[n:]
        if 0 < n <= 21
        else "0." + "0" * -n + d
        if -6 < n <= 0
        else d[0]
        + ("." + d[1:] if k > 1 else "")
        + f"e{'+' if n > 0 else '-'}{abs(n - 1)}"
    )
    return ("-" if sign else "") + out


def js_size(v) -> int:
    """`v`'s size in UTF-8 bytes as JavaScript's JSON.stringify writes it (raw non-ASCII, no
    spaces, numbers in its form); Invalid for a number past float64."""
    if isinstance(v, bool) or v is None:
        return len(json.dumps(v))
    if isinstance(v, (int, float)):
        if not _number(v):
            raise Invalid("the sliders or live objects have a number past float64")
        return len(js_number(v))
    if isinstance(v, str):
        return len(json.dumps(v, ensure_ascii=False).encode("utf-8", "surrogatepass"))
    if isinstance(v, list):
        return 2 + max(len(v) - 1, 0) + sum(map(js_size, v))
    return (  # a dict: "key":value pairs
        2
        + max(len(v) - 1, 0)
        + sum(js_size(str(k)) + 1 + js_size(x) for k, x in v.items())
    )


def check_tree(
    tree,
    names,
    what: str = "a tree",
    functions: dict = FUNCTIONS,
    most: int | None = None,
) -> None:
    """Invalid unless `tree` is a tree over `names` (and pi, e) and `functions` within the
    node (`most`, by default the live cap) and depth caps."""
    nodes, most = 0, LIVE["nodes"] if most is None else most

    def walk(node, depth: int):
        nonlocal nodes
        nodes += 1
        if depth > LIVE["depth"]:
            raise Invalid(f"{what} is nested more than {LIVE['depth']} deep")
        if nodes > most:
            raise Invalid(f"{what} has more than {most} nodes")
        if isinstance(node, str):
            if node not in names and node not in CONSTANTS:
                raise Invalid(f"{what} uses {node!r}, a name it may not use")
            return
        if _number(node):
            return
        if not (isinstance(node, list) and node and isinstance(node[0], str)):
            raise Invalid(f"{what} is not a number, a name or [op, …args]")
        op, args = node[0], node[1:]
        if op in ("+", "*"):
            ok = len(args) >= 2
        elif op in ("-", "/", "^"):
            ok = len(args) == 2
        elif op == "neg":
            ok = len(args) == 1
        elif op in functions:
            ok = len(args) == functions[op]
        else:
            raise Invalid(f"{what} uses {op!r}, which is not an operator or function")
        if not ok:
            raise Invalid(f"{what} gives {op!r} {len(args)} arguments")
        for a in args:
            walk(a, depth + 1)

    walk(tree, 1)


def _range(v) -> bool:
    return isinstance(v, list) and len(v) == 2 and all(map(_number, v)) and v[0] < v[1]


def _samples(v) -> bool:
    return _integer(v, 2, 10000)


def _grid(v, lo: int, hi: int) -> bool:
    return isinstance(v, list) and len(v) == 2 and all(_integer(n, lo, hi) for n in v)


def _trees(e: dict, field: str, n: int, names, what: str) -> None:
    v = e.get(field)
    if not (isinstance(v, list) and len(v) == n):
        raise Invalid(f"{what}'s {field} is not {n} trees")
    for t in v:
        check_tree(t, names, f"{what}'s {field}")


def check_live(meta: dict) -> None:
    """Invalid unless the header's "sliders" and "live" (if any) keep every rule above."""
    if "sliders" not in meta and "live" not in meta:
        return
    if meta.get("form") != "drawn":
        raise Invalid("only a drawn film has sliders and live objects")
    sliders, live = meta.get("sliders", []), meta.get("live", [])  # absent: none
    if not isinstance(sliders, list) or len(sliders) > LIVE["sliders"]:
        raise Invalid(f"the sliders are not a list of at most {LIVE['sliders']}")
    if not isinstance(live, list) or len(live) > LIVE["live"]:
        raise Invalid(f"the live objects are not a list of at most {LIVE['live']}")
    # a number's glyphs count apart
    bare = [
        {k: v for k, v in e.items() if k != "glyphs"} if isinstance(e, dict) else e
        for e in live
    ]
    size = js_size(sliders) + js_size(bare)
    if size > LIVE["json"]:
        raise Invalid(
            f"the sliders and live objects take more than {LIVE['json']} bytes"
        )
    glyphs = sum(
        js_size(e["glyphs"]) for e in live if isinstance(e, dict) and "glyphs" in e
    )
    if glyphs > LIVE["glyph_json"]:
        raise Invalid(f"the numbers' glyphs take more than {LIVE['glyph_json']} bytes")
    slides, names, ranges = len(meta.get("slides", [])), [], {}
    for s in sliders:
        if not isinstance(s, dict):
            raise Invalid("a slider is not an object")
        name = s.get("name")
        if not (
            isinstance(name, str) and NAME.fullmatch(name) and name not in RESERVED
        ):
            raise Invalid(f"a slider's name is not a name a tree may use: {name!r}")
        if name in names:
            raise Invalid(f"two sliders are named {name!r}")
        names.append(name)
        if not (isinstance(s.get("label"), str) and len(s["label"]) <= 40):
            raise Invalid(
                f"slider {name}'s label is not a string of at most 40 characters"
            )
        lo, hi, value = s.get("min"), s.get("max"), s.get("value")
        if not (_number(lo) and _number(hi) and lo < hi):
            raise Invalid(f"slider {name}'s min and max are not finite, min < max")
        if not (_number(value) and lo <= value <= hi):
            raise Invalid(f"slider {name}'s value is not within its min and max")
        ranges[name] = (lo, hi)
        digits = s.get("digits")
        if not _integer(digits, 0, 6):
            raise Invalid(f"slider {name}'s digits are not 0 to 6")
        section = s.get("section")
        if "section" in s and not _integer(section, 0, slides - 1):
            raise Invalid(f"slider {name}'s section is not one of the film's slides")
    objects = meta.get("objects", [])
    if not isinstance(objects, list) or not all(
        isinstance(o, dict) and isinstance(o.get("id"), int) for o in objects
    ):
        raise Invalid("the objects are not a list of objects with ids")
    ids, seen = {o["id"] for o in objects}, set()
    for i, e in enumerate(live):
        if not isinstance(e, dict):
            raise Invalid(f"live object {i} is not an object")
        obj, part, kind = e.get("object"), e.get("part", 0), e.get("kind")
        what = f"live object {i} ({kind})"
        if not (_number(obj) and obj in ids):
            raise Invalid(f"{what} is not one of the film's objects")
        if not _integer(part, 0, 2**32 - 1):
            raise Invalid(f"{what}'s part is not a record index")
        hide = e.get("hide", [])
        if not (
            isinstance(hide, list)
            and len(hide) <= LIVE["hide"]
            and all(_integer(h, 0, 2**32 - 1) for h in hide)
            and len(set(hide)) == len(hide)
            and part not in hide
        ):
            raise Invalid(
                f"{what}'s hide is not at most {LIVE['hide']} unique record indexes, "
                "without its part"
            )
        if (obj, part) in seen:
            raise Invalid(f"{what} draws object {obj}'s part {part} again")
        seen.add((obj, part))
        if kind not in VARIABLES:
            raise Invalid(
                f"live object {i}'s kind is not one of {', '.join(VARIABLES)}"
            )
        m, size = e.get("map"), 12 if kind in SURFACES else 6
        mapped = kind not in UNMAPPED
        if mapped and not (
            isinstance(m, list) and len(m) == size and all(map(_number, m))
        ):
            raise Invalid(f"{what}'s map is not {size} finite numbers")
        own = [*VARIABLES[kind], *names]
        if "style" in e or kind == "style":
            check_style(e, kind, names, what)
        if kind == "style":
            continue
        if kind == "number":
            check_number(e, names, what)
            continue
        if kind in RUNG4:
            check_rung4(e, kind, own, names, what)
            continue
        if kind in DESIGNS:
            check_design(e, kind, names, what)
            continue
        if kind == "fractal":
            check_fractal(e, names, what, ranges)
            continue
        if kind == "point":
            at = e.get("at")
            if not (isinstance(at, list) and len(at) == 2):
                raise Invalid(f"{what}'s at is not [x tree, y tree]")
            for t in at:
                check_tree(t, names, f"{what}'s at")
            continue
        span = "t" if kind == "curve" else "x"
        if not _range(e.get(span)):
            raise Invalid(f"{what}'s {span} is not a range [lo, hi], lo < hi")
        if kind == "riemann":
            check_tree(e.get("n"), names, f"{what}'s n")
            if e.get("rule") not in RULES:
                raise Invalid(f"{what}'s rule is not one of {', '.join(RULES)}")
        elif not _samples(e.get("samples")):
            raise Invalid(f"{what}'s samples are not 2 to 10000")
        if kind == "curve":
            xy = e.get("xy")
            if not (isinstance(xy, list) and len(xy) == 2):
                raise Invalid(f"{what}'s xy is not [x tree, y tree]")
            for t in xy:
                check_tree(t, own, f"{what}'s xy")
        else:
            check_tree(e.get("y"), own, f"{what}'s y")
    if sum(live_work(e) for e in live) > LIVE["work"]:
        raise Invalid(
            f"the live objects evaluate more than {LIVE['work']} tree nodes a move"
        )
    check_outputs(live)


def _nodes(tree) -> int:
    return 1 + sum(map(_nodes, tree[1:])) if isinstance(tree, list) else 1


def live_work(e: dict) -> int:
    """A checked live object's worst case for one slider move, as Capy counts it: each
    tree's nodes times how often its builder evaluates it; a style's trees once per
    element (a Riemann sum's rectangles, at most 1000, a field's arrows)."""
    kind, trees = e["kind"], lambda key: sum(map(_nodes, e[key]))
    cells = lambda key: e[key][0] * e[key][1]
    elements, work = 1, 0
    if kind == "point":
        work = trees("at")
    elif kind in ("graph", "area"):
        work = e["samples"] * _nodes(e["y"])
    elif kind == "curve":
        work = e["samples"] * trees("xy")
    elif kind == "riemann":
        elements = 1000
        work = _nodes(e["n"]) + elements * _nodes(e["y"])
    elif kind == "implicit":
        work = LIVE["implicit_evaluations"] * cells("grid") * _nodes(e["f"])
    elif kind == "field":
        elements = cells("arrows")
        work = elements * (trees("uv") + _nodes(e["length"]))
    elif kind == "stream":
        work = cells("lines") * e["steps"] * trees("uv")
    elif kind in SURFACES:
        corners = (e["grid"][0] + 1) * (e["grid"][1] + 1)
        work = corners * (trees("xyz") if kind == "surface_uv" else _nodes(e["z"]))
    elif kind == "number":
        work = _nodes(e["value"])
    elif kind == "lsystem":
        # its trees once, then each letter of its longest string and each step it draws
        longest, steps = lsystem_growth(e["axiom"], e["rules"], int(e["max_depth"]))
        work = _nodes(e["depth"]) + sum(
            _nodes(e[k]) for k in ("angle", "step", "heading")
        )
        work += trees("start") + int(longest + steps)
    elif kind == "ifs":
        # its trees once, then each iteration of the chaos game as 4 nodes
        work = sum(sum(map(_nodes, m)) for m in e["maps"]) + trees("weights")
        work += LIVE["ifs_iteration"] * (e["skip"] + e["points"])
    elif kind == "fractal":
        # its trees once a move (a field's f and an iterate's trees once per pixel, on the GPU)
        work = sum(map(_nodes, fractal_trees(e)))
    style = e.get("style", {})
    for key in ("fill", "stroke"):
        c = style.get(key)
        if isinstance(c, list):
            work += elements * sum(map(_nodes, c))
        elif isinstance(c, dict):
            work += elements * _nodes(c["t"])
    for key in ("fill_opacity", "stroke_opacity", "stroke_width"):
        if key in style:
            work += elements * _nodes(style[key])
    return work


def check_rung4(e: dict, kind: str, own: list, names: list, what: str) -> None:
    """Invalid unless an implicit curve, a field, streamlines or a surface keeps its rules."""
    a, b = ("u", "v") if kind == "surface_uv" else ("x", "y")
    for span in (a, b):
        if not _range(e.get(span)):
            raise Invalid(f"{what}'s {span} is not a range [lo, hi], lo < hi")
    if kind == "implicit":
        g, cells = e.get("grid"), LIVE["implicit_cells"]
        if not (_grid(g, 2, cells) and g[0] * g[1] <= LIVE["implicit_grid"]):
            raise Invalid(
                f"{what}'s grid is not 2 to {cells} cells each way, "
                f"{LIVE['implicit_grid']} in all"
            )
        check_tree(e.get("f"), own, f"{what}'s f")
    elif kind == "field":
        if not _grid(e.get("arrows"), 1, LIVE["arrows"]):
            raise Invalid(f"{what}'s arrows are not 1 to {LIVE['arrows']} each way")
        for k in ("tip", "width"):
            if not (_number(e.get(k)) and 0 < e[k] <= LIVE["arrow_size"]):
                raise Invalid(
                    f"{what}'s {k} is not above 0, at most {LIVE['arrow_size']}"
                )
        _trees(e, "uv", 2, own, what)
        check_tree(e.get("length"), ["r", *names], f"{what}'s length")
    elif kind == "stream":
        g = e.get("lines")
        if not (_grid(g, 1, LIVE["lines"]) and g[0] * g[1] <= LIVE["lines"]):
            raise Invalid(f"{what}'s lines are not {LIVE['lines']} in all")
        if not (_number(e.get("dt")) and e["dt"] > 0):
            raise Invalid(f"{what}'s dt is not above 0")
        if not _integer(e.get("steps"), 1, LIVE["steps"]):
            raise Invalid(f"{what}'s steps are not 1 to {LIVE['steps']}")
        box = e.get("box")
        if not (
            isinstance(box, list)
            and len(box) == 4
            and _range(box[:2])
            and _range(box[2:])
        ):
            raise Invalid(f"{what}'s box is not [x0, x1, y0, y1]")
        _trees(e, "uv", 2, own, what)
    else:
        if not _grid(e.get("grid"), 1, LIVE["surface_cells"]):
            raise Invalid(
                f"{what}'s grid is not 1 to {LIVE['surface_cells']} cells each way"
            )
        if "colormap" in e and not _range(e["colormap"]):
            raise Invalid(f"{what}'s colormap is not a range [lo, hi], lo < hi")
        if kind == "surface":
            check_tree(e.get("z"), own, f"{what}'s z")
        else:
            _trees(e, "xyz", 3, own, what)
    # r, u and v are not reserved names: a slider may take one where nothing reads it
    mine = {"field": ("r",), "surface_uv": ("u", "v")}.get(kind, ())
    if shadowed := [n for n in names if n in mine]:
        raise Invalid(f"{what} has a slider named {shadowed[0]}, its own variable")


def lsystem_growth(axiom: str, rules: dict, depth: int) -> tuple[float, float]:
    """The longest string an L-system grows to at any depth up to `depth`, and the most steps
    it draws (F and G), counted with each letter's rule (its counts' matrix), never expanded;
    counts saturate at SATURATED."""
    letters = sorted(set(axiom).union(rules, *rules.values()))
    at = {c: i for i, c in enumerate(letters)}
    bodies = [[at[c] for c in rules.get(s, s)] for s in letters]
    draws = [at[c] for c in DRAWS if c in at]
    count = [0.0] * len(letters)
    for c in axiom:
        count[at[c]] += 1
    longest, most = float(len(axiom)), sum(count[i] for i in draws)
    for _ in range(depth):
        grown = [0.0] * len(letters)
        for i, n in enumerate(count):
            if n:
                for j in bodies[i]:
                    grown[j] = min(grown[j] + n, SATURATED)
        count = grown
        longest = max(longest, min(sum(count), SATURATED))
        most = max(most, min(sum(count[i] for i in draws), SATURATED))
    return longest, most


def _balanced(text: str) -> bool:
    """Whether every ] closes a [ before it, and every [ is closed."""
    depth = 0
    for c in text:
        depth += (c == "[") - (c == "]")
        if depth < 0:
            return False
    return depth == 0


def check_design(e: dict, kind: str, names: list, what: str) -> None:
    """Invalid unless an L-system or an IFS keeps addendum 3's rules; an L-system whose string
    or steps outgrow the caps at any depth up to its max_depth is refused."""
    if kind == "ifs":
        maps, weights = e.get("maps"), e.get("weights")
        if not (isinstance(maps, list) and 1 <= len(maps) <= LIVE["maps"]):
            raise Invalid(f"{what}'s maps are not 1 to {LIVE['maps']}")
        for k, m in enumerate(maps):
            if not (isinstance(m, list) and len(m) == 6):
                raise Invalid(f"{what}'s map {k} is not six trees [a, b, c, d, e, f]")
            for t in m:
                check_tree(t, names, f"{what}'s map {k}")
        if not (isinstance(weights, list) and len(weights) == len(maps)):
            raise Invalid(f"{what}'s weights are not one tree per map")
        for t in weights:
            check_tree(t, names, f"{what}'s weights")
        if not _integer(e.get("points"), 1, LIVE["ifs_points"]):
            raise Invalid(f"{what}'s points are not 1 to {LIVE['ifs_points']}")
        if not _integer(e.get("skip"), 0, LIVE["ifs_skip"]):
            raise Invalid(f"{what}'s skip is not 0 to {LIVE['ifs_skip']}")
        if not _integer(e.get("seed"), 0, 2**32 - 1):
            raise Invalid(f"{what}'s seed is not a whole number 0 to 2^32 - 1")
        return
    axiom, rules, cap = e.get("axiom"), e.get("rules"), LIVE["symbols"]
    word = lambda v, lo: (
        isinstance(v, str)
        and lo <= len(v) <= cap
        and LETTERS.fullmatch(v)
        and _balanced(v)
    )
    if not word(axiom, 1):
        raise Invalid(
            f"{what}'s axiom is not 1 to {cap} letters (A-Z, a-z, + - [ ] |), its brackets closed"
        )
    if not (isinstance(rules, dict) and len(rules) <= LIVE["rules"]):
        raise Invalid(f"{what}'s rules are not up to {LIVE['rules']} letters' rules")
    for key, body in rules.items():
        if not (len(key) == 1 and key.isascii() and key.isalpha()):
            raise Invalid(f"{what} has a rule for {key!r}, not one letter")
        if not word(body, 0):
            raise Invalid(
                f"{what}'s rule for {key} is not up to {cap} letters, its brackets closed"
            )
    if not _integer(e.get("max_depth"), 0, LIVE["max_depth"]):
        raise Invalid(f"{what}'s max_depth is not 0 to {LIVE['max_depth']}")
    longest, steps = lsystem_growth(axiom, rules, int(e["max_depth"]))
    if longest > LIVE["lsystem_length"] or steps > LIVE["lsystem_steps"]:
        raise Invalid(
            f"{what} grows past {LIVE['lsystem_length']} letters or {LIVE['lsystem_steps']} "
            f"steps by depth {int(e['max_depth'])}"
        )
    check_tree(e.get("depth"), names, f"{what}'s depth")
    own = ["d", *names]
    for key in ("angle", "step", "heading"):
        check_tree(e.get(key), own, f"{what}'s {key}")
    _trees(e, "start", 2, own, what)
    if "d" in names:
        raise Invalid(f"{what} has a slider named d, its own variable")


def _color(v) -> bool:
    return (
        isinstance(v, list)
        and len(v) == 3
        and all(_number(x) and 0 <= x <= 1 for x in v)
    )


def check_fractal(e: dict, names: list, what: str, ranges: dict) -> None:
    """Invalid unless a fractal keeps addendum 4's rules (an iterate addendum 5's); `ranges`
    holds each slider's (min, max)."""
    kernel, box, colors = e.get("kernel"), e.get("box"), e.get("colors")
    if kernel not in KERNELS:
        raise Invalid(f"{what}'s kernel is not one of {', '.join(KERNELS)}")
    if "style" in e:
        raise Invalid(f"{what} has a style (a fractal's colours are its own)")
    if not (
        isinstance(box, list) and len(box) == 4 and _range(box[:2]) and _range(box[2:])
    ):
        raise Invalid(f"{what}'s box is not [x0, x1, y0, y1], x0 < x1, y0 < y1")
    if any(abs(x) > 100 for x in box):
        raise Invalid(f"{what}'s box is past 100 scene units")
    _trees(e, "window", 4, names, what)
    if not (isinstance(colors, list) and 2 <= len(colors) <= LIVE["colors"]):
        raise Invalid(f"{what}'s colors are not 2 to {LIVE['colors']}")
    if not all(map(_color, [*colors, e.get("inside")])):
        raise Invalid(
            f"{what} has a colour (or its inside) that is not [r, g, b] in 0-1"
        )
    if kernel == "field":
        if not _range(e.get("range")):
            raise Invalid(f"{what}'s range is not [lo, hi], lo < hi")
        check_tree(e.get("f"), ["x", "y", *names], f"{what}'s f")
        return
    if not _integer(e.get("iterations"), 1, LIVE["iterations"]):
        raise Invalid(f"{what}'s iterations are not 1 to {LIVE['iterations']}")
    if kernel == "iterate":
        check_iterate(e, names, what, ranges)
        return
    if kernel == "newton":
        cs, cap = e.get("coefficients"), LIVE["coefficients"]
        if not (isinstance(cs, list) and 3 <= len(cs) <= cap):
            raise Invalid(f"{what}'s coefficients are not 3 to {cap}")
        for c in cs:
            if not (isinstance(c, list) and len(c) == 2):
                raise Invalid(f"{what}'s coefficient is not two trees [re, im]")
            for t in c:
                check_tree(t, names, f"{what}'s coefficients")
        return
    if not _integer(e.get("power"), 2, LIVE["power"]):
        raise Invalid(f"{what}'s power is not 2 to {LIVE['power']}")
    cycle = e.get("cycle")
    if not (_number(cycle) and 0 < cycle <= LIVE["iterations"]):
        raise Invalid(f"{what}'s cycle is not above 0 and at most {LIVE['iterations']}")
    if kernel == "julia":
        _trees(e, "c", 2, names, what)


def _whole(v, lo: int, hi: int, ranges: dict) -> bool:
    """A whole number in [lo, hi], or a slider whose range lies in it (read rounded)."""
    if isinstance(v, str):
        return v in ranges and lo <= ranges[v][0] and ranges[v][1] <= hi
    return _integer(v, lo, hi)


def step_cost(tree, ranges: dict) -> float:
    """A checked complex tree's GPU cost per evaluation, as Capy counts it (about complex
    adds): `^` squares and multiplies at its costliest exponent (a slider's range rounded half
    to even, as the shader rounds; 15 costs more than 16)."""
    if not isinstance(tree, list):
        return 0
    op, args = tree[0], tree[1:]
    if op == "^":
        n = args[1]
        lo, hi = (
            (round(ranges[n][0]), round(ranges[n][1]))
            if isinstance(n, str)
            else (int(n),) * 2
        )
        steps = max(
            e.bit_length() + e.bit_count() - 1 if e else 0 for e in range(lo, hi + 1)
        )
        return step_cost(args[0], ranges) + COMPLEX_COST["*"] * steps
    times = len(args) - 1 if op in ("+", "*") else 1
    return sum(step_cost(a, ranges) for a in args) + COMPLEX_COST.get(op, 1) * times


def _powers(tree, ranges: dict, what: str) -> None:
    """Invalid unless each `^` in a checked complex tree is to a whole exponent."""
    if not isinstance(tree, list):
        return
    if tree[0] == "^" and not _whole(tree[2], 0, LIVE["exponent"], ranges):
        raise Invalid(
            f"{what} has a power not to a whole number or a slider within 0-{LIVE['exponent']}"
        )
    for a in tree[1:]:
        _powers(a, ranges, what)


def check_iterate(e: dict, names: list, what: str, ranges: dict) -> None:
    """Invalid unless an iterate fractal keeps addendum 5's rules."""
    own = [*COMPLEX_NAMES, *COMPLEX_FUNCTIONS]
    if shadowed := [n for n in names if n in own]:
        raise Invalid(f"{what} has a slider named {shadowed[0]}, its own variable")
    plane = ["p", "i", *names]
    for key, allowed in (
        ("z0", plane),
        ("c", plane),
        ("step", ["z", "c", "w", *plane]),
    ):
        check_tree(
            e.get(key),
            allowed,
            f"{what}'s {key}",
            COMPLEX_FUNCTIONS,
            LIVE["complex_nodes"],
        )
        _powers(e[key], ranges, f"{what}'s {key}")
    cycle = e.get("cycle")
    if not (_number(cycle) and 0 < cycle <= LIVE["iterations"]):
        raise Invalid(f"{what}'s cycle is not above 0 and at most {LIVE['iterations']}")
    stop = e.get("stop")
    if not isinstance(stop, dict):
        raise Invalid(f"{what} has no stop")
    if "escape" in stop:
        r = stop["escape"]
        if len(stop) != 1 or not (_number(r) and 2 <= r <= LIVE["escape"]):
            raise Invalid(
                f"{what}'s stop is not an escape radius of 2 to {LIVE['escape']:g}"
            )
        if "degree" in e and not _whole(e["degree"], 2, LIVE["exponent"], ranges):
            raise Invalid(
                f"{what}'s degree is not a whole number or a slider within 2-{LIVE['exponent']}"
            )
    else:
        lo, hi = LIVE["converge"]
        eps = stop.get("converge")
        if (
            len(stop) != 2
            or stop.get("color") not in ("angle", "count")
            or not (_number(eps) and lo <= eps <= hi)
        ):
            raise Invalid(
                f"{what}'s stop is not escape, nor converge ({lo:g} to {hi:g}) with color "
                "angle or count"
            )
        if "degree" in e:
            raise Invalid(f"{what} has a degree but converges")
    work = e["iterations"] * (step_cost(e["step"], ranges) + LIVE["loop_cost"])
    if work > LIVE["gpu_work"]:
        raise Invalid(
            f"{what}'s step and iterations are past {LIVE['gpu_work']} GPU units a pixel"
        )


def fractal_trees(e: dict) -> list:
    """A fractal's trees: its window and its kernel's own."""
    own = {"julia": e.get("c", []), "field": [e.get("f")]}.get(e["kernel"], [])
    if e["kernel"] == "iterate":
        own = [e["z0"], e["c"], e["step"], *([e["degree"]] if "degree" in e else [])]
    if e["kernel"] == "newton":
        own = [t for c in e["coefficients"] for t in c]
    return [*e["window"], *own]


def check_style(e: dict, kind: str, names: list, what: str) -> None:
    """Invalid unless a live object's style keeps addendum 2's rules: colours (three trees or
    a gradient), opacities and a stroke width in the sliders, and its kind's element
    variables but for the width."""
    style = e.get("style")
    if not isinstance(style, dict):
        raise Invalid(f"{what} has no style object")
    own = [*ELEMENTS.get(kind, ()), *names]
    if kind in SURFACES and "colormap" in e and ("fill" in style or "stroke" in style):
        raise Invalid(f"{what}: a surface coloured by its colormap keeps its colours")
    for key in ("fill", "stroke"):
        if key not in style:
            continue
        c = style[key]
        if isinstance(c, list) and len(c) == 3:
            for t in c:
                check_tree(t, own, f"{what}'s {key}")
        elif isinstance(c, dict):
            if c.get("mix") not in MIXES:
                raise Invalid(f"{what}'s {key} mixes neither in oklab nor in srgb")
            stops = c.get("stops")
            if not (
                isinstance(stops, list)
                and 2 <= len(stops) <= LIVE["stops"]
                and all(
                    isinstance(rgb, list)
                    and len(rgb) == 3
                    and all(_number(v) and 0 <= v <= 1 for v in rgb)
                    for rgb in stops
                )
            ):
                raise Invalid(
                    f"{what}'s {key} has not 2 to {LIVE['stops']} stops of three numbers in 0-1"
                )
            check_tree(c.get("t"), own, f"{what}'s {key}")
        else:
            raise Invalid(f"{what}'s {key} is not three trees or a gradient")
    for key in ("fill_opacity", "stroke_opacity"):
        if key in style:
            check_tree(style[key], own, f"{what}'s {key}")
    if "stroke_width" in style:
        check_tree(style["stroke_width"], names, f"{what}'s stroke_width")
    if (
        kind in ELEMENTS
        and "style" in e
        and (taken := [n for n in names if n in ("i", "n")])
    ):
        raise Invalid(f"{what} has a slider named {taken[0]}, its own variable")


def check_number(e: dict, names: list, what: str) -> None:
    """Invalid unless a number keeps addendum 2's rules: its value in the sliders and its
    named outputs, its layout and the glyphs it may draw."""
    own = list(names)
    refs = e.get("from", {})
    if not (isinstance(refs, dict) and len(refs) <= LIVE["from"]):
        raise Invalid(f"{what}'s from is not up to {LIVE['from']} named outputs")
    for name, ref in refs.items():
        if not (NAME.fullmatch(name) and name not in RESERVED and name not in names):
            raise Invalid(f"{what}'s from name {name!r} is not a free variable name")
        if not (
            isinstance(ref, dict)
            and _number(ref.get("object"))
            and _integer(ref.get("part", 0), 0, 2**32 - 1)
            and ref.get("output") in ("area", "sum", "x", "y")
        ):
            raise Invalid(f"{what}'s from {name} is not an object, part and output")
        own.append(name)
    digits = e.get("digits")
    if not _integer(digits, 0, 6):
        raise Invalid(f"{what}'s digits are not 0 to 6")
    if not (isinstance(e.get("sign"), bool) and isinstance(e.get("commas"), bool)):
        raise Invalid(f"{what} has no sign and commas")
    size = LIVE["glyph_size"]
    if not (_number(e.get("gap")) and 0 <= e["gap"] <= size):
        raise Invalid(f"{what}'s gap is not 0 to {size} units")
    anchor = e.get("anchor")
    if not (
        isinstance(anchor, list)
        and len(anchor) == 2
        and all(_number(v) and abs(v) <= LIVE["anchor"] for v in anchor)
    ):
        raise Invalid(
            f"{what} has no anchor of two numbers within {LIVE['anchor']} units"
        )
    edge = e.get("edge")
    if not (
        isinstance(edge, list)
        and len(edge) == 2
        and all(_integer(v, -1, 1) for v in edge)
    ):
        raise Invalid(f"{what}'s edge is not two of -1, 0 and 1")
    glyphs = e.get("glyphs")
    if not isinstance(glyphs, dict):
        raise Invalid(f"{what} has no glyphs")
    needed = "0123456789-" + "." * (digits > 0) + "," * e["commas"] + "+" * e["sign"]
    if missing := [c for c in needed if c not in glyphs]:
        raise Invalid(f"{what} has no glyph for {missing[0]!r}")
    for c, g in glyphs.items():
        if not (len(c) == 1 and c in GLYPHS):
            raise Invalid(f"{what} has a glyph for {c!r}, not one of {GLYPHS}")
        box = g.get("box") if isinstance(g, dict) else None
        if not (
            isinstance(box, list)
            and len(box) == 2
            and all(_number(v) and 0 <= v <= size for v in box)
        ):
            raise Invalid(f"{what}'s glyph {c!r} has no box of two sizes")
        points, subpaths = g.get("points"), g.get("subpaths")
        cubics = len(points) // 8 if isinstance(points, list) else 0
        if not (
            isinstance(points, list)
            and len(points) % 8 == 0
            and 1 <= cubics <= LIVE["glyph_cubics"]
            and all(_number(v) and abs(v) <= size for v in points)
        ):
            raise Invalid(
                f"{what}'s glyph {c!r} is not 1 to {LIVE['glyph_cubics']} cubics within {size} units"
            )
        if not (
            isinstance(subpaths, list)
            and len(subpaths) % 3 == 0
            and 1 <= len(subpaths) // 3 <= LIVE["glyph_subpaths"]
        ):
            raise Invalid(
                f"{what}'s glyph {c!r} has not 1 to {LIVE['glyph_subpaths']} subpaths"
            )
        for k in range(0, len(subpaths), 3):
            first, end, closed = subpaths[k : k + 3]
            if not (
                _integer(first, 0, cubics - 1)
                and _integer(end, 0, cubics)
                and end > first
                and _integer(closed, 0, 1)
            ):
                raise Invalid(
                    f"{what}'s glyph {c!r} has a subpath that isn't [first, end, closed]"
                )
    check_tree(e.get("value"), own, f"{what}'s value")


def check_outputs(live: list) -> None:
    """Invalid unless every output a number reads is another live object's, of a kind that
    has it."""
    for i, e in enumerate(live):
        if e.get("kind") != "number":
            continue
        for name, ref in e.get("from", {}).items():
            source = next(
                (
                    s
                    for j, s in enumerate(live)
                    if j != i
                    and s.get("object") == ref["object"]
                    and s.get("part", 0) == ref.get("part", 0)
                ),
                None,
            )
            if source is None or ref["output"] not in OUTPUTS.get(
                source.get("kind"), ()
            ):
                raise Invalid(
                    f"live object {i} reads {name} from no live object with output {ref['output']}"
                )
