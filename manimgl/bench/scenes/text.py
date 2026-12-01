from manimlib import *


class TextScene(Scene):
    def construct(self):
        title = Text("Capy plays ManimGL", font_size=60)
        title.to_edge(UP)
        lines = VGroup(
            Text("Paths are drawn, not filmed"),
            Text("Colours, opacity and strokes", t2c={"Colours": YELLOW}),
            Text("Slides from next_section", font_size=36),
        ).arrange(DOWN, buff=0.5)
        lines.set_color_by_gradient(BLUE, GREEN)
        self.play(Write(title), run_time=1.5)
        self.play(LaggedStartMap(FadeIn, lines, shift=0.5 * UP), run_time=1.5)
        self.next_section("transform")
        self.play(Transform(lines[0], Text("Morphs keep their glyphs").move_to(lines[0])))
        self.play(title.animate.set_color(RED).scale(0.8), run_time=1)
        self.wait(0.5)
