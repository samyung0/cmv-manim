from manimlib import *


class SurfaceScene(ThreeDScene):
    def construct(self):
        axes = ThreeDAxes((-3, 3), (-3, 3), (-1, 2))
        surface = ParametricSurface(
            lambda u, v: np.array([u, v, 0.6 * np.cos(u) * np.sin(v)]),
            u_range=(-3, 3), v_range=(-3, 3), resolution=(41, 41),
            color=BLUE,
        )
        surface.set_opacity(0.9)
        dots = DotCloud(np.random.uniform(-3, 3, (60, 3)) * [1, 1, 0.3], color=YELLOW, radius=0.05)
        self.frame.reorient(-30, 70)
        self.add(axes)
        self.play(ShowCreation(surface), run_time=1.5)
        self.add(dots)
        self.play(self.frame.animate.increment_theta(90 * DEG), run_time=3)
        self.play(self.frame.animate.reorient(20, 40).scale(1.2), run_time=1.5)
