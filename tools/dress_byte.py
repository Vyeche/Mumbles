#!/usr/bin/python3
"""Gives Byte the red scarf and slightly shorter arms.

Reads Vye's drawings in assets/byte/plain and writes assets/byte/byte-*.png. Then run
tools/make_byte.py. Needs the system's Python, for cairo:

    /usr/bin/python3 tools/dress_byte.py
"""
import math
from pathlib import Path

import cairo
import numpy as np

FOLDER = Path(__file__).resolve().parent.parent / "assets" / "byte"
W, H, K = 300, 290, 4       # the drawings' size; K: drawn this much larger, then made smaller
RED, FOLD = (.87, .13, .16), (.64, .06, .11)

# The head: its middle, the top of its outline, how far the neck tilts (degrees), and how far the
# knot is turned to one side. None of it has to be exact: the scarf goes behind the head.
NECKS = {
    "1": (150.5, 62, 0, 0), "2": (148, 61.5, 0, 5), "3": (142, 62, -8, 0), "4": (149.5, 62, 0, 0),
    "5": (154, 57, 0, 5), "6": (149.5, 57, 0, 5), "7": (154, 57, 0, 5), "8": (155.3, 57, 0, 5),
    "9": (156, 45, -6, 0), "10": (157, 73, 3, 4), "12": (113.5, 79, -26, 0),
    "13": (147.5, 91, 0, 4), "14": (146, 96, 3, 3), "16": (202, 153, 78, 0), "tada": (151.2, 62, 0, 0),
}
# Sides with a raised arm (-1 left, 1 right). There the band runs on behind the head, or its end
# would lie on the arm as a corner. With both arms up it also sits higher, over the old neck line.
RAISED = {"4": (1,), "9": (-1, 1), "tada": (-1, 1)}
# The sleeping Byte's bubble, which stays in front of the scarf
BUBBLE = ((144, 197), (146, 188), (152, 181), (160, 178), (169, 180), (175, 187), (177, 198), (180, 208),
          (187, 217), (178, 220.5), (168, 220.5), (157, 217.5), (149, 211), (145, 203))

# Arms that hang beside the body: how much shorter, where that begins and ends (y), and the
# outer edge of the body's own side line, as (y, x)
HANGING = {
    "1": [(13, 168, 206, ((170, 121), (182, 117.3), (191, 114.2), (200, 112), (209, 110.3), (218, 110), (240, 110))),
          (13, 168, 206, ((170, 181), (182, 184), (188, 187), (194, 188.2), (200, 190), (206, 191), (212, 192), (240, 192.3)))],
    "2": [(13, 168, 206, ((170, 126), (183, 124.3), (191, 120.7), (201, 118), (211, 115), (221, 112), (231, 109.3), (240, 110.5))),
          (12, 166, 204, ((166, 176), (176, 179), (181, 181), (186, 183), (191, 185), (201, 187), (211, 188), (226, 187.6), (240, 185.5)))],
    "3": [(13, 170, 208, ((170, 122), (181, 118), (186, 116), (191, 114), (201, 112), (216, 110), (231, 110), (240, 111))),
          (13, 168, 206, ((170, 179), (181, 182), (186, 184), (191, 186), (201, 189), (211, 191), (221, 192.5), (240, 192.5)))],
    "4": [(13, 168, 206, ((170, 123), (181, 119), (186, 117), (191, 115), (201, 112), (211, 110.6), (221, 110), (240, 110)))],
    "6": [(12, 160, 198, ((165, 129), (176, 127), (181, 124.6), (185, 122), (190, 119.7), (195, 118), (200, 116), (205, 114), (211, 112.8),
                          (217, 113.6), (221, 114.2), (224, 114.4)))],
}
# Other arms: how much shorter, the shoulder, the way the arm points, over what length it gives way,
# and the outline of the place where the arm is
LEFT, RIGHT = 40, 260
def beside(x, edge):
    """Everything on one side of the body, along the outer edge of its line, given as (y, x)."""
    return [(x, edge[0][0]), *((b, a) for a, b in edge), (x, edge[-1][0])]
_57L = (9, (110, 172), (-.46, .89), 24, beside(LEFT, ((150, 140), (178, 135), (188, 118.5), (194, 117.3), (206, 117.3), (226, 118))))
_57R = (8, (186, 172), (.82, .57), 20, beside(RIGHT, ((160, 178), (170, 182), (178, 184), (186, 186), (190, 187), (194, 188),
                                                      (206, 188), (210, 187), (216, 186), (224, 184))))
ARMS = {
    "4": [(10, (186, 160), (.75, -.66), 26, [(180, 100), (RIGHT, 100), (RIGHT, 200), (189, 200), (186, 178)])],
    "5": [_57L, _57R], "7": [_57L, _57R],
    "8": [(9, (111, 172), (-.46, .89), 24, beside(LEFT, ((150, 141), (178, 136), (188, 119.5), (194, 118.3), (206, 118.3), (226, 119)))),
          (8, (187, 172), (.82, .57), 20, beside(RIGHT, ((160, 179), (170, 183), (178, 185), (186, 187), (190, 188), (194, 188.4),
                                                         (206, 189), (210, 188), (216, 187), (224, 185))))],
    "6": [(9, (180, 164), (.49, .87), 26, beside(RIGHT, ((160, 174), (170, 179), (174, 181), (178, 182), (182, 183), (186, 184),
                                                         (190, 185), (198, 186), (206, 185.6), (210, 185), (214, 184), (222, 184))))],
    "9": [(10, (118, 143), (-.77, -.63), 26, [(LEFT, 90), (125, 90), (125, 166), (LEFT, 180)]),
          (10, (192, 140), (.68, -.73), 26, [(185, 80), (RIGHT, 80), (RIGHT, 180), (199, 160), (190, 150)])],
    "10": [(9, (106, 172), (-.72, .69), 24, beside(LEFT, ((155, 125), (186, 122), (190, 110), (196, 107), (200, 106), (204, 105), (218, 104)))),
           (9, (192, 176), (.7, .71), 22, beside(RIGHT, ((165, 188), (184, 183), (190, 183), (198, 182.6), (206, 182), (218, 181))))],
    "12": [(8, (108, 196), (-.68, .73), 22, beside(LEFT, ((180, 118), (190, 114), (194, 116), (198, 118), (202, 120), (206, 122),
                                                          (210, 124), (214, 125), (218, 127), (222, 127), (240, 122))))],
    "tada": [(10, (118, 160), (-.76, -.65), 26, [(LEFT, 100), (125, 100), (125, 160), (116, 176), (LEFT, 200)]),
             (10, (184.4, 160), (.76, -.65), 26, [(RIGHT, 100), (177, 100), (177, 160), (186, 176), (RIGHT, 200)])],
}


def soft(t):
    t = np.clip(t, 0, 1)
    return t * t * (3 - 2 * t)


def pixels(surface):
    surface.flush()
    return np.ndarray((surface.get_height(), surface.get_width(), 4), np.uint8, surface.get_data())


def area(points, head=None) -> np.ndarray:
    """A large picture that is 1 inside the points and outside the head."""
    mask = cairo.ImageSurface(cairo.FORMAT_ARGB32, W * K, H * K)
    c = cairo.Context(mask)
    c.scale(K, K)
    for p in points:
        c.line_to(*p)
    c.fill()
    if head:
        c.set_operator(cairo.OPERATOR_CLEAR)
        c.arc(*head, 0, 2 * math.pi)
        c.fill()
    return pixels(mask)[..., 3:] / 255.0


def look_up(picture, x, y):
    """The picture's colours at x and y, which lie between its pixels."""
    x, y = np.clip(x * K - .5, 0, W * K - 1.01), np.clip(y * K - .5, 0, H * K - 1.01)
    a, b = x.astype(int), y.astype(int)
    fx, fy = (x - a)[..., None], (y - b)[..., None]
    return ((picture[b, a] * (1 - fx) + picture[b, a + 1] * fx) * (1 - fy)
            + (picture[b + 1, a] * (1 - fx) + picture[b + 1, a + 1] * fx) * fy)


def shorter_arms(picture, name):
    """Slides each hand towards its shoulder. The hand keeps its shape; the upper arm gives way."""
    y, x = (np.mgrid[0:H * K, 0:W * K] + .5) / K
    middle, top, *_ = NECKS[name]
    for less, begin, end, edge in HANGING.get(name, ()):
        ys, xs = zip(*edge)
        left = xs[-1] < 150
        from_y = np.minimum(y + less * soft((y - begin) / (end - begin)), ys[-1] + 3)  # below the hand is nothing
        rows = np.arange(100, H + 40, .5)   # the same edge without corners, or the arm would get them too
        round_ = np.exp(-(np.arange(-30, 30.5, .5) / 9) ** 2 / 2)
        slope = (xs[-3] - xs[2]) / (ys[-3] - ys[2])
        smooth = np.interp(rows, ys, xs)
        smooth[rows < ys[1]] = xs[1] + slope * (rows[rows < ys[1]] - ys[1])
        smooth = np.convolve(np.pad(smooth, 60, "edge"), round_ / round_.sum(), "valid")
        from_x = x - np.interp(y, rows, smooth) + np.interp(from_y, rows, smooth)  # stays along the body
        gap = 5 * soft((y - (ys[-1] if name == "6" else 228) + less) / 3)  # below the hand, look past the body's line
        gap *= soft((5 - abs(x - np.interp(y, ys, xs))) / 3)
        from_x += -gap if left else gap
        near = [(ey, ex + (.5 if left else -.5)) for ey, ex in edge]
        mask = area(beside(LEFT if left else RIGHT, near))
        picture = picture * (1 - mask) + look_up(picture, from_x, from_y) * mask
    for less, (sx, sy), (ux, uy), over, place in ARMS.get(name, ()):
        away = less * soft(((x - sx) * ux + (y - sy) * uy) / over)
        mask = area(place, (middle, top + 52.3, 53.5))
        picture = picture * (1 - mask) + look_up(picture, x + ux * away, y + uy * away) * mask
    if name == "12":  # this arm hangs in front of the body, which fills in below the hand
        away = 9 * soft((y - 188) / 24) * (1 - soft((y - 220) / 13))
        mask = area([(159, 184), (191, 184), (191, 200), (187, 233), (159, 233)])
        picture = picture * (1 - mask) + look_up(picture, x, y + away) * mask
        light = soft((picture.min(axis=2) - 185) / 25) * soft((y - 219) / 2) * soft((237 - y) / 4) \
            * soft((x - 160) / 3) * soft((189 - x) / 8)
        picture += (255 - picture) * light[..., None]  # the hand's old shadow
    if name == "2":  # the hip, which the longer arm used to hide
        c = cairo.Context(stroke := cairo.ImageSurface(cairo.FORMAT_ARGB32, W * K, H * K))
        c.scale(K, K)
        c.move_to(119.2, 207)
        c.curve_to(117.4, 215, 113, 224, 112.6, 243)
        c.set_line_width(4.8)
        c.set_line_cap(cairo.LINE_CAP_ROUND)
        c.stroke()
        line = pixels(stroke)[..., 3:] / 255.0
        outside = area([(100, 219), (113.6, 219), (111.8, 226), (110.6, 233), (110.2, 243), (100, 243)])
        picture = picture * (1 - outside) * (1 - line) + np.array([0, 0, 0, 255.0]) * line
    return picture


def scarf(c, name):
    """A band around the neck whose ends go behind the head, two even ends, and the knot over both.
    It is drawn as if Byte stood straight, then tilted around the middle of the head."""
    middle, top, tilt, turned = NECKS[name]

    def ink(width=3.5):
        c.set_source_rgb(*RED)
        c.fill_preserve()
        c.set_source_rgb(0, 0, 0)
        c.set_line_width(width)
        c.set_line_join(cairo.LINE_JOIN_ROUND)
        c.stroke()

    def fold():
        c.set_source_rgb(*FOLD)
        c.set_line_width(2)
        c.set_line_cap(cairo.LINE_CAP_ROUND)
        c.stroke()

    c.save()
    c.set_fill_rule(cairo.FILL_RULE_EVEN_ODD)
    if name == "16":
        c.rectangle(0, 0, W, H)
        for p in BUBBLE:
            c.line_to(*p)
        c.close_path()
        c.clip()
    raised = RAISED.get(name, ())
    c.translate(middle, top + (47 if len(raised) == 2 else 49))
    c.rotate(math.radians(tilt))
    c.rectangle(-W, -H, 2 * W, 2 * H)       # everywhere but the head, which stays in front
    c.new_sub_path()
    c.arc(0, 0, 50.3, 0, 2 * math.pi)
    c.save()
    c.clip()
    c.set_fill_rule(cairo.FILL_RULE_WINDING)
    c.move_to(-29, 39)                      # the band
    c.curve_to(-20, 51, -9, 53, 0, 53)
    c.curve_to(9, 53, 20, 51, 29, 39)
    if 1 in raised:
        c.line_to(37, 30)
        c.curve_to(31, 54, 14, 65, 0, 65)
    else:
        c.line_to(31, 46.5)
        c.curve_to(25, 59, 12, 65, 0, 65)
    if -1 in raised:
        c.curve_to(-14, 65, -31, 54, -37, 30)
    else:
        c.curve_to(-12, 65, -25, 59, -31, 46.5)
    c.close_path()
    ink()
    for s in (-1, 1):
        c.move_to(s * 10 + turned * .6, 59)
        if s in raised:
            c.curve_to(s * 15, 58, s * 19, 56, s * 23, 52)
        else:
            c.curve_to(s * 17, 58, s * 22, 55, s * 26, 50)
        fold()
    c.restore()
    c.set_fill_rule(cairo.FILL_RULE_WINDING)
    c.translate(turned, 59 - turned * turned / 60)
    c.save()
    c.rotate(math.radians(-tilt if name != "16" else -tilt + 35))  # the ends hang down
    for s in (-1, 1):
        c.move_to(0, 4)
        c.curve_to(s * 3, 14, s * 3, 24, s * 7, 37)
        c.curve_to(s * 16, 29, s * 17, 17, s * 6, 3)
        c.close_path()
        ink()
        c.move_to(s * 6, 11)
        c.curve_to(s * 8.5, 17, s * 9, 22, s * 9, 27)
        fold()
    c.restore()
    c.move_to(-6, -6)                       # the knot
    c.curve_to(-3, -8, 3, -8, 6, -6)
    c.curve_to(8.5, -2, 8.5, 3, 6, 7)
    c.curve_to(3, 9, -3, 9, -6, 7)
    c.curve_to(-8.5, 3, -8.5, -2, -6, -6)
    c.close_path()
    ink()
    c.restore()


def dress(name) -> cairo.ImageSurface:
    big = cairo.ImageSurface(cairo.FORMAT_ARGB32, W * K, H * K)
    c = cairo.Context(big)
    c.scale(K, K)
    c.set_source_surface(cairo.ImageSurface.create_from_png(str(FOLDER / "plain" / f"byte-{name}.png")))
    c.paint()
    pixels(big)[:] = np.clip(shorter_arms(pixels(big).astype(float), name) + .5, 0, 255).astype(np.uint8)
    big.mark_dirty()
    scarf(c, name)
    small = cairo.ImageSurface(cairo.FORMAT_ARGB32, W, H)
    c = cairo.Context(small)
    c.scale(1 / K, 1 / K)
    c.set_source_surface(big)
    c.get_source().set_filter(cairo.FILTER_BEST)
    c.paint()
    return small


if __name__ == "__main__":
    for name in NECKS:
        dress(name).write_to_png(str(FOLDER / f"byte-{name}.png"))
    print(f"Dressed {len(NECKS)} drawings.")
