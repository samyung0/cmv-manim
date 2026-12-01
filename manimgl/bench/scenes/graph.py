from manimlib import *


class GraphScene(Scene):
    def construct(self):
        axes = Axes((-3, 3), (-2, 2), width=10, height=6)
        sine = axes.get_graph(np.sin, color=BLUE)
        para = axes.get_graph(lambda x: 0.3 * x**2 - 1, color=YELLOW)
        label = Text("sin x", font_size=36, color=BLUE).next_to(sine.get_end(), UR, buff=0.1)
        self.play(ShowCreation(axes), run_time=1)
        self.play(ShowCreation(sine), FadeIn(label), run_time=1.5)
        dot = Dot(color=RED)
        dot.move_to(axes.i2gp(-3, sine))
        self.add(dot)
        t = ValueTracker(-3)
        dot.add_updater(lambda d: d.move_to(axes.i2gp(t.get_value(), sine)))
        self.play(t.animate.set_value(3), run_time=2)
        self.play(ReplacementTransform(sine.copy(), para), run_time=1.5)
        self.wait(0.5)
