from manimlib import *


class FillScene(Scene):
    def construct(self):
        squares = VGroup(*(
            Square(2).set_fill(color, 0.5).set_stroke(WHITE, 3)
            for color in (RED, GREEN, BLUE)
        )).arrange(RIGHT, buff=-0.7)
        circle = Circle(radius=1.5).set_fill(YELLOW, 0.3).set_stroke(YELLOW, 6)
        circle.shift(1.5 * DOWN)
        star = RegularPolygon(5).scale(1.2).set_fill(PURPLE, 0.8).set_stroke(width=0).to_corner(UL)
        self.play(FadeIn(squares), DrawBorderThenFill(star), run_time=1.5)
        self.play(GrowFromCenter(circle))
        self.play(Rotate(squares, PI / 4), circle.animate.set_fill(TEAL, 0.7), run_time=1.5)
        self.play(squares[1].animate.set_fill(opacity=0.1).shift(UP), run_time=1)
        self.wait(0.5)
