from pathlib import Path

from manimlib import *
from PIL import Image as PILImage


def picture() -> str:
    """A small generated picture (no binary file in the repository)."""
    path = Path(__file__).with_name("picture.png")
    if not path.exists():
        y, x = np.mgrid[0:96, 0:128]
        rgb = np.stack([x * 2, y * 2, 255 - x - y // 2], -1).clip(0, 255).astype(np.uint8)
        PILImage.fromarray(rgb).save(path)
    return str(path)


class CameraScene(Scene):
    def construct(self):
        plane = NumberPlane()
        shapes = VGroup(
            Circle(radius=0.6).set_fill(RED, 0.6).move_to([-4, 2, 0]),
            Square(1.2).set_fill(GREEN, 0.6).move_to([4, -2, 0]),
            Triangle().set_fill(BLUE, 0.6).move_to([3, 2.5, 0]),
        )
        image = ImageMobject(picture(), height=2).move_to([-3.5, -2, 0])
        title = Text("A fixed title", font_size=40).to_edge(UP).fix_in_frame()
        self.add(plane, shapes, image, title)
        self.wait(0.5)
        self.play(self.frame.animate.scale(0.5).move_to(shapes[0]), run_time=1.5)
        self.play(self.frame.animate.move_to(shapes[1]), run_time=1.5)
        self.play(self.frame.animate.scale(2.5).move_to(ORIGIN), run_time=1.5)
        self.play(self.frame.animate.rotate(20 * DEG), run_time=1)
        self.wait(0.5)
