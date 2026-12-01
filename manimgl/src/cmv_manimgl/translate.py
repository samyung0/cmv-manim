"""A running ManimGL scene, as ManimGX's feeder takes it: a camera and a display list.

Each frame, every ManimGL mobject that ManimGL draws is translated into ManimGX mobjects, in
ManimGL's drawing order: its render groups, each group's family split into batches of one
shader, and within a batch of paths every fill before every stroke (strokes first for
`stroke_behind`), as ManimGL draws a batch. So a path becomes two ManimGX paths, its fill and
its stroke.

A translation is kept per ManimGL mobject and redone only when the mobject's data (or what else
it is drawn from: the frame's scale for strokes, the camera for shading) changes: an unchanged
mobject hands the feeder the same ManimGX mobject, whose record the feeder keeps, and nothing is
uploaded again. A path that only moves, turns or scales keeps its shape, placed anew (`fit`):
ManimGL's points are float32, so a moved copy is not an exact affine image, and ManimGX's own
test (to 1e-7 of its canonical form) would upload it again.

What ManimGL's shaders do that ManimGX's player does not is done here:
    - fills are drawn at 1.007 times their opacity (ManimGL's winding fill draws alpha a as
      0.95 a, then scales the canvas by 1.06 as it composites it), and an opaque fill's border
      (`fill_border_width`) is a stroke of its color;
    - stroke widths follow the frame's scale (constant on screen), unless
      `scale_stroke_with_zoom`;
    - a surface's shading (reflectiveness, gloss, shadow, from the camera's light) is computed
      per vertex, as ManimGL's vertex shader does, and drawn unlit;
    - a dot is 0.75 pixels smaller (ManimGL fades its edge in inside its radius);
    - the camera is ManimGL's: its projection is written into the view directly.
"""

import numpy as np
from manimgx.drawing.geometry import Blend
from manimgx.mobject import MeshMobject as GxMesh
from manimgx.mobject import PMobject as GxCloud
from manimgx.mobject import VMobject as GxPath
from manimgx.rendering import feed
from manimlib.constants import FRAME_HEIGHT, FRAME_WIDTH
from manimlib.mobject.types.dot_cloud import DotCloud
from manimlib.mobject.types.image_mobject import ImageMobject
from manimlib.mobject.types.surface import Surface, TexturedSurface
from manimlib.mobject.types.vectorized_mobject import VMobject
from manimlib.utils.iterables import batch_by_property
from PIL import Image

FILL_ALPHA = 0.95 * 1.06  # ManimGL's fill frag (0.95 a), then its canvas composite (× 1.06)
GRADIENT_ROWS = 16  # at most, for a path whose color varies along its points
CLEAR = np.array([[0.0, 0.0, 0.0, 0.0]])


def curves(points: np.ndarray, ends: np.ndarray) -> np.ndarray:
    """ManimGL's path points as ManimGX's cubic control points (see `elevate`)."""
    return elevate(points, ends)[0]


def joins(n: int, ends: np.ndarray) -> np.ndarray:
    """Which of n ManimGL curves join one subpath to the next (the curve after each inner
    end)."""
    out = np.zeros(n, dtype=bool)
    after = np.asarray(ends[:-1], dtype=int) // 2
    out[after[after < n]] = True
    return out


def elevate(
    points: np.ndarray, ends: np.ndarray, keep: np.ndarray | None = None
) -> tuple[np.ndarray, np.ndarray]:
    """ManimGL's quadratic Béziers (anchors at even indices, handles at odd, anchors shared)
    as cubic control points, four per curve, ManimGX's form. Subpaths end at `ends` (ManimGL's
    `get_subpath_end_indices`); the curve joining one to the next is dropped, so the next
    begins where it does, which is ManimGX's subpath break. Degree elevation is exact:
    (p0, p1, p2) is (p0, p0 + 2/3 (p1 - p0), p2 + 2/3 (p1 - p2), p2). `elevate` also returns
    which of ManimGL's curves are kept; `keep` overrides which (a morph keeps a curve that only
    one of its ends drops, as a straight line)."""
    p = np.asarray(points, dtype=float)
    n = (len(p) - 1) // 2
    if n < 1:
        return np.zeros((0, 3)), np.zeros(0, dtype=bool)
    p0, p1, p2 = p[0 : 2 * n : 2], p[1 : 2 * n : 2], p[2 : 2 * n + 1 : 2]
    if keep is None:
        keep = ~joins(n, ends)
    out = np.empty((n, 4, 3))
    out[:, 0], out[:, 3] = p0, p2
    out[:, 1] = p0 + 2.0 / 3.0 * (p1 - p0)
    out[:, 2] = p2 + 2.0 / 3.0 * (p1 - p2)
    return out[keep].reshape(-1, 3), keep


def pace(keep: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """ManimGL's partial (`pointwise_become_partial(source, a, b)`: a window over its curves,
    joins between subpaths counted) as ManimGX's reveal window: (fraction of ManimGL's curves,
    ManimGX's curve parameter u) at each curve's end. A join, which ManimGX has no curve for,
    spans no u."""
    n = len(keep)
    return np.arange(n + 1) / max(n, 1), np.r_[0.0, np.cumsum(keep)]


def fit(base: np.ndarray, points: np.ndarray) -> np.ndarray | None:
    """The affine map A (3×4) with points = A·[base, 1], if there is one to within float32's
    rounding of their size (4e-6 of it: a thousandth of a pixel); else None."""
    if base.shape != points.shape or len(base) < 4:
        return None
    tolerance = 4e-6 * (1.0 + np.abs(points).max())
    shift = (points - base).mean(axis=0)
    if np.abs(base + shift - points).max() <= tolerance:  # moved only: an exact identity
        return np.hstack([np.eye(3), shift[:, None]])
    rows = np.hstack([base, np.ones((len(base), 1))])
    a = np.linalg.lstsq(rows, points, rcond=None)[0]
    if np.abs(rows @ a - points).max() > tolerance:
        return None
    return np.ascontiguousarray(a.T)


def rows(rgba: np.ndarray) -> np.ndarray:
    """A brush's rows: one if every point has the same color, else up to GRADIENT_ROWS of them,
    evenly along the points (ManimGX draws them as a gradient from the first point to the
    last)."""
    rgba = np.asarray(rgba, dtype=float)
    if len(rgba) == 0 or (rgba == rgba[0]).all():
        return rgba[:1] if len(rgba) else CLEAR
    k = min(GRADIENT_ROWS, len(rgba))
    return rgba[np.round(np.linspace(0, len(rgba) - 1, k)).astype(int)]


def placed(entry: "Entry", part: str, cubic: np.ndarray) -> Blend:
    """The geometry of a path's part: the shape it had, placed anew if these points are an
    affine image of it (`fit`), else a new shape."""
    base = entry.base.get(part)
    a = None if base is None else fit(base[0], cubic)
    if a is None:
        entry.base[part] = (cubic, Blend.of(cubic))
        return entry.base[part][1]
    ((m, shape),) = base[1].terms
    return Blend(((feed.place(a, m), shape),), len(cubic))


PARTIAL = "_cmv_partial"  # on a ManimGL path: (its points, the source's, a, b) of its last partial
MORPH = "_cmv_morph"  # on a ManimGL path: (its points, both ends' points, alpha) of its last morph


def partial(o_partial):
    """ManimGL's `VMobject.pointwise_become_partial`, which also notes what it became a part
    of (PARTIAL): translated, the part is its source's shape revealed in a window, not a new
    shape every frame."""

    def pointwise_become_partial(self, vmobject, a, b):
        source = vmobject.get_points().copy()
        out = o_partial(self, vmobject, a, b)
        self.__dict__[PARTIAL] = (self.data["point"].tobytes(), source, float(a), float(b))
        return out

    return pointwise_become_partial


def morph(o_interpolate, straight_path):
    """ManimGL's `Mobject.interpolate`, which also notes, for a path moved along straight lines
    (Transform's default), what it is between (MORPH): translated, it is a blend of its two
    ends' shapes, which are uploaded once, not a new shape every frame."""

    def interpolate(self, mobject1, mobject2, alpha, path_func=straight_path):
        out = o_interpolate(self, mobject1, mobject2, alpha, path_func)
        if (
            isinstance(self, VMobject)
            and path_func is straight_path
            and "point" not in self.locked_data_keys
        ):
            ends = (mobject1.get_points().copy(), mobject2.get_points().copy())
            self.__dict__[MORPH] = (self.data["point"].tobytes(), *ends, float(alpha))
        return out

    return interpolate


class Path(GxPath):
    """A ManimGX path whose gradient runs from its first point to its last, as a ManimGL color
    that varies along the points does."""

    axis = (np.zeros(3), np.zeros(3))

    def get_gradient_start_and_end_points(self):
        return self.axis


def shade(rgba, points, normals, shading, light, eye) -> np.ndarray:
    """ManimGL's `add_light` (finalize_color.glsl), per vertex."""
    reflectiveness, gloss, shadow = shading
    out = np.array(rgba, dtype=float)
    to_camera = eye - points
    to_camera /= np.maximum(np.linalg.norm(to_camera, axis=1, keepdims=True), 1e-12)
    to_light = light - points
    to_light /= np.maximum(np.linalg.norm(to_light, axis=1, keepdims=True), 1e-12)
    light_to_normal = np.sum(to_light * normals, axis=1)
    bright = np.maximum(light_to_normal, 0) * reflectiveness
    reflection = -to_light + 2 * light_to_normal[:, None] * normals
    light_to_cam = np.sum(reflection * to_camera, axis=1)
    bright = bright + gloss * np.exp(-3 * (1 - light_to_cam) ** 2)
    out[:, :3] += (1 - out[:, :3]) * bright[:, None]
    dark = np.where(light_to_normal < 0, -light_to_normal * shadow, 0.0)
    out[:, :3] *= 1 - dark[:, None]
    return out


class Camera:
    """What the feeder reads of a camera, from ManimGL's: the view (see `uniform`) and the
    mobjects fixed in the frame."""

    def __init__(self, gl_camera):
        self.gl = gl_camera
        self.fixed_in_frame_mobjects: set = set()

    def uniform(self, width: int, height: int) -> tuple[bytes, np.ndarray, bool]:
        """`feed.view`'s result for ManimGL's camera frame: ManimGL's projection
        (emit_gl_Position.glsl), in the layout ManimGX's player reads. 2D (orthographic, the
        painter's order) while the frame looks straight down z (turned about z at most), 3D
        (depth tested) once it tilts."""
        frame, cam = self.gl.frame, self.gl
        s = frame.get_scale()
        c = np.asarray(frame.get_center(), dtype=float)
        f = frame.get_focal_distance()
        r = frame.get_inverse_camera_rotation_matrix()  # world → camera axes
        three_d = not np.allclose(r[2], [0.0, 0.0, 1.0])
        kx, ky = 2 / (FRAME_WIDTH * s), 2 / (FRAME_HEIGHT * s)
        rc = r @ c
        if three_d:
            projection = np.array(
                [
                    [*(kx * r[0]), -kx * rc[0]],
                    [*(ky * r[1]), -ky * rc[1]],
                    [0.0, 0.0, 0.0, feed.NEAR / f],
                    [*(-r[2] / f), (f + rc[2]) / f],
                ]
            )
            toward, bias = r[2], feed.ON_3D
            eye = [*(c + f * r[2]), 1.0]
        else:
            projection = np.array(
                [
                    [*(kx * r[0]), -kx * rc[0]],
                    [*(ky * r[1]), -ky * rc[1]],
                    [0.0, 0.0, 0.0, 0.5],
                    [0.0, 0.0, 0.0, 1.0],
                ]
            )
            toward, bias, eye = np.array([0.0, 0.0, 1.0]), 0.0, [0.0] * 4
        overlay = np.diag([2 / FRAME_WIDTH, 2 / FRAME_HEIGHT, 0.0, 1.0])
        light = np.asarray(cam.light_source.get_center(), dtype=float)
        lights = feed.lighting(self, []) if three_d else [0.0] * (16 * feed.LIGHTS)
        uniform = np.concatenate(
            [
                projection.T.ravel(),
                overlay.T.ravel(),
                [width, height, height / (FRAME_HEIGHT * s), 1.0],
                [*light, float(three_d)],
                [*toward, bias],
                cam.background_rgba,
                eye,
                [2 if three_d else 0, 1.0, 0.0, 0.0],
                lights,
                [0.0, 0.3, 0.0, 0.0],
            ]
        ).astype("<f4")
        return uniform.tobytes(), projection, three_d

    @property
    def light_source(self):  # for feed.lighting
        return self.gl.light_source


O_VIEW = feed.view


def view(camera, width, height, lights=None):
    """`feed.view`, which reads a ManimGL camera through `Camera.uniform`."""
    if isinstance(camera, Camera):
        return camera.uniform(width, height)
    return O_VIEW(camera, width, height, lights)


class Entry:
    """A ManimGL mobject's translation, and what it was made from."""

    __slots__ = ("base", "fill", "key", "mob", "parts", "stroke")

    def __init__(self, mob):
        self.mob, self.key = mob, None
        self.base: dict = {}  # per part, the points its shape was made from and that blend
        self.fill = self.stroke = None
        self.parts: list = []


class Translator:
    """Translates a ManimGL scene, frame by frame (see the module's docstring)."""

    def __init__(self, scene):
        self.scene = scene
        self.camera = Camera(scene.camera)
        self.entries: dict[int, Entry] = {}
        self.textures: dict[str, np.ndarray] = {}
        self.unsupported: set[str] = set()  # kinds of mobject drawn as nothing

    def frame(self) -> tuple[Camera, list]:
        """The camera and display list of the scene as it is now."""
        scene, ctx = self.scene, self.scene.camera.ctx
        frame = scene.frame
        scale = frame.get_scale()
        eye = np.asarray(frame.get_implied_camera_location(), dtype=float)
        light = np.asarray(scene.camera.light_source.get_location(), dtype=float)
        out, fixed, seen = [], set(), {}
        for group in scene.render_groups:
            family = group.family_members_with_points()
            for batch, _ in batch_by_property(
                family, lambda m: m.get_shader_wrapper(ctx).get_id()
            ):
                fills, strokes, others = [], [], []
                for mob in batch:
                    entry = self.entry(mob, scale, eye, light)
                    seen[id(mob)] = entry
                    made = [p for p in (entry.fill, entry.stroke, *entry.parts) if p]
                    if mob.is_fixed_in_frame():
                        fixed.update(made)
                    if entry.fill is not None:
                        fills.append(entry.fill)
                    if entry.stroke is not None:
                        strokes.append(entry.stroke)
                    others += entry.parts
                behind = isinstance(batch[0], VMobject) and batch[0].stroke_behind
                out += (strokes + fills) if behind else (fills + strokes)
                out += others
        self.entries = seen  # forget what is no longer drawn
        self.camera.fixed_in_frame_mobjects = fixed
        return self.camera, out

    def entry(self, mob, scale, eye, light) -> Entry:
        entry = self.entries.get(id(mob))
        if entry is None or entry.mob is not mob:
            entry = Entry(mob)
        if isinstance(mob, VMobject):
            zoom = 1.0 if mob.uniforms.get("scale_stroke_with_zoom") else scale
            key = (mob.data.tobytes(), zoom)
            if key != entry.key:
                self.path(mob, entry, zoom)
        elif isinstance(mob, Surface) and not isinstance(mob, TexturedSurface):
            shaded = tuple(mob.shading) != (0.0, 0.0, 0.0)
            indices = mob.get_shader_vert_indices()
            key = (
                mob.data.tobytes(),
                indices.tobytes(),
                tuple(mob.shading),
                (eye.tobytes(), light.tobytes()) if shaded else None,
            )
            if key != entry.key:
                self.surface(mob, entry, indices, eye, light)
        elif isinstance(mob, DotCloud):
            pixel = self.scene.camera.get_pixel_size()
            key = (mob.data.tobytes(), pixel)
            if key != entry.key:
                self.cloud(mob, entry, pixel)
        elif isinstance(mob, ImageMobject):
            key = (mob.data.tobytes(), mob.image_path)
            if key != entry.key:
                self.image(mob, entry)
        else:
            key = None
            if type(mob).__name__ != "CameraFrame":
                self.unsupported.add(type(mob).__name__)
        entry.key = key
        return entry

    # ── kinds ──
    def path(self, mob, entry: Entry, zoom: float) -> None:
        data = mob.data
        points = data["point"].astype(float)
        cubic, _ = elevate(points, mob.get_subpath_end_indices_from_points(points))
        mixed = self.morph(mob, entry, len(cubic))
        fill = data["fill_rgba"].astype(float)
        if len(cubic) and fill[:, 3].any():
            fill[:, 3] = np.minimum(fill[:, 3] * FILL_ALPHA, 1.0)
            g = entry.fill or Path(stroke_width=0)
            g._geometry = mixed or placed(entry, "fill", cubic)
            g.axis = (cubic[0], cubic[-1])
            # ManimGL's fill border (`fill_border_width`, Text's 0.5): a stroke of the fill's
            # color along its edge, blended by max, so drawn here only where the fill is opaque
            border = float(data["fill_border_width"][:, 0].mean())
            opaque = border > 0 and fill[:, 3].min() >= 0.99
            g.paint = g.paint.but(
                fill=rows(fill),
                stroke=rows(fill) if opaque else CLEAR,
                stroke_width=border * zoom if opaque else 0.0,
            )
            entry.fill = g
        else:
            entry.fill = None
        stroke = data["stroke_rgba"].astype(float)
        width = data["stroke_width"][:, 0].astype(float)
        if not (len(cubic) and stroke[:, 3].any() and width.any()):
            entry.stroke = None
            return
        # a partial of another path (ShowCreation, Write): that path, revealed in a window
        window, whole = None, cubic
        partial = mob.__dict__.get(PARTIAL)
        if partial is not None and partial[0] == data["point"].tobytes():
            source = partial[1]
            whole, keep = elevate(source, mob.get_subpath_end_indices_from_points(source))
            window = (np.array(partial[2:]), pace(keep))
        g = entry.stroke or Path(stroke_width=0)
        if window is None and mixed is not None:
            g._geometry = mixed
        else:
            g._geometry = placed(entry, "stroke", whole)
        g.axis = (whole[0], whole[-1])
        g.paint = g.paint.but(
            fill=CLEAR,
            stroke=rows(stroke),
            stroke_width=float(width.mean()) * zoom,
            trim=np.array([0.0, 1.0]) if window is None else window[0],
            pace=None if window is None else window[1],
        )
        entry.stroke = g

    def morph(self, mob, entry: Entry, n: int) -> Blend | None:
        """A path between two others (MORPH, its points as noted): their shapes blended,
        (1 - alpha) A + alpha B, of the curves the path keeps (n of them)."""
        noted = mob.__dict__.get(MORPH)
        if noted is None or noted[0] != mob.data["point"].tobytes():
            return None
        _, a, b, alpha = noted
        if len(a) != len(b) or alpha <= 0 or alpha >= 1:
            return None
        # the curves the path keeps, of both ends: a join of the path is one of both (its
        # handle on its anchor in both), and a curve only one end joins with is a line there
        points = mob.data["point"]
        keep = ~joins((len(a) - 1) // 2, mob.get_subpath_end_indices_from_points(points))
        ca, cb = elevate(a, (), keep)[0], elevate(b, (), keep)[0]
        ((m, shape),) = placed(entry, "a", ca).terms
        f = fit(ca, cb)
        if f is not None:  # B is A moved: one shape, between its two places
            mix = (1 - alpha) * np.hstack([np.eye(3), np.zeros((3, 1))]) + alpha * f
            return Blend(((feed.place(mix, m), shape),), n)
        ((mb, shape_b),) = placed(entry, "b", cb).terms
        return Blend((((1 - alpha) * m, shape), (alpha * mb, shape_b)), n)

    def surface(self, mob, entry: Entry, indices, eye, light) -> None:
        data = mob.data
        points = data["point"].astype(float)
        if len(points) == 0 or len(indices) == 0:
            entry.parts = []
            return
        rgba = data["rgba"].astype(float)
        if tuple(mob.shading) != (0.0, 0.0, 0.0):
            normal = np.cross(data["du_point"] - points, data["dv_point"] - points)
            mag = np.linalg.norm(normal, axis=1, keepdims=True)
            flat = mag[:, 0] < 1e-10
            normal = normal / np.where(mag < 1e-10, 1.0, mag)
            normal[flat] = np.c_[
                np.zeros((flat.sum(), 2)), np.sign(points[flat, 2])
            ]
            rgba = shade(rgba, points, normal, mob.shading, light, eye)
        rgba = np.clip(rgba, 0.0, 1.0)
        triangles = np.asarray(indices, dtype=np.int64).reshape(-1, 3)
        g = entry.parts[0] if entry.parts else None
        if g is None:
            g = GxMesh(points, triangles)
        else:
            g.points = points
            g.triangles = triangles
        g.paint = g.paint.but(fill=rgba[:1] if (rgba == rgba[0]).all() else rgba)
        entry.parts = [g]

    def cloud(self, mob, entry: Entry, pixel: float) -> None:
        data = mob.data
        points = data["point"].astype(float)
        if len(points) == 0:
            entry.parts = []
            return
        g = entry.parts[0] if entry.parts else GxCloud()
        g.points = points
        rgba = data["rgba"].astype(float)
        # ManimGL fades a dot's edge in over 1.5 pixels inside its radius: half way, 0.75 in
        radius = max(float(data["radius"][:, 0].mean()) - 0.75 * pixel, 0.25 * pixel)
        g.paint = g.paint.but(
            fill=rows(rgba) if (rgba == rgba[0]).all() else rgba,
            stroke_width=200 * radius,
        )
        entry.parts = [g]

    def image(self, mob, entry: Entry) -> None:
        data = mob.data
        pixels = self.textures.get(mob.image_path)
        if pixels is None:
            pixels = np.asarray(Image.open(mob.image_path).convert("RGBA"))
            pixels.flags.writeable = False
            self.textures[mob.image_path] = pixels
        points = data["point"].astype(float)
        uvs = data["im_coords"].astype(float)
        triangles = np.arange(len(points)).reshape(-1, 3)
        g = entry.parts[0] if entry.parts else None
        if g is None:
            g = GxMesh(points, triangles, uvs=uvs, texture=pixels)
        else:
            g.points = points
            g.uvs = uvs
        g.paint = g.paint.but(fill=[[1.0, 1.0, 1.0, float(data["opacity"].mean())]])
        entry.parts = [g]
