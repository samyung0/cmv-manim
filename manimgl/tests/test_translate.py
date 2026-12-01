import numpy as np
from manimgx.drawing.geometry import subpath_ranges
from manimgx.rendering.feed import Feeder
from manimlib import BLUE, RIGHT, Circle, Scene, Square, VMobject

from cmv_manimgl import translate


def test_quadratic_to_cubic_is_exact():
    rng = np.random.default_rng(1)
    q = rng.normal(size=(9, 3))  # four quadratics, one subpath
    c = translate.curves(q, np.array([8])).reshape(-1, 4, 3)
    t = np.linspace(0, 1, 17)[:, None]
    for i, (p0, p1, p2) in enumerate(zip(q[0:-1:2], q[1::2], q[2::2])):
        quad = (1 - t) ** 2 * p0 + 2 * (1 - t) * t * p1 + t**2 * p2
        a, b, cc, d = c[i]
        cubic = (1 - t) ** 3 * a + 3 * (1 - t) ** 2 * t * b + 3 * (1 - t) * t**2 * cc + t**3 * d
        np.testing.assert_allclose(cubic, quad, rtol=0, atol=1e-14)


def test_subpaths_stay_apart():
    path = VMobject()
    path.set_points_as_corners([[0, 0, 0], [1, 0, 0], [1, 1, 0], [0, 0, 0]])
    path.add_subpath(Square(0.5).shift(3 * RIGHT).get_points())
    points = path.get_points()
    cubic = translate.curves(points, path.get_subpath_end_indices_from_points(points))
    ranges = subpath_ranges(cubic, 1e-6)
    assert [closed for _, _, closed in ranges] == [True, True]


class Counting:
    """A recorder that counts what the feeder uploads."""

    def __init__(self):
        self.uploads = 0

    def _upload(self, *a, **k):
        self.uploads += 1

    add_path = add_rows = add_mesh = add_points = add_texture = _upload

    def stored(self):
        return 0, 0

    def evict(self, keys):
        pass




def test_an_unchanged_object_is_not_uploaded_again():
    scene = Scene(file_writer_config={"write_to_movie": False})
    square = Square().set_fill(BLUE, 0.5)
    circle = Circle().shift(2 * RIGHT)
    scene.add(square, circle)
    translator, recorder = translate.Translator(scene), Counting()
    feeder = Feeder(320, 180, recorder)
    _, first = feeder.frame(*translator.frame())[:2]
    assert recorder.uploads > 0
    made = recorder.uploads
    kept = [id(m) for m in translator.frame()[1]]
    for _ in range(3):
        circle.shift(0.1 * RIGHT)  # moved, not reshaped
        camera, mobjects = translator.frame()
        view, records, _ = feeder.frame(camera, mobjects)
    assert recorder.uploads == made
    assert [id(m) for m in mobjects][:2] == kept[:2]  # the square's translations, as they were
    assert records[:2 * 336] == first[:2 * 336]
