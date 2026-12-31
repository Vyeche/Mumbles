#!/usr/bin/python3
"""Cuts the sheets of Byte in other clothes into single pictures.

Reads assets/byte/sheets/NAME.png (four rows of four, in the order below) and writes
assets/byte/NAME/byte-*.png. The white around Byte and the shadow on the floor go, the arms get
as short as in the other drawings (tools/dress_byte.py), and each drawing ends up in the same
place as its original, so nothing jumps. Then run tools/make_byte.py. Needs the system's Python:

    /usr/bin/python3 tools/cut_outfits.py
"""
import cairo
import numpy as np

from dress_byte import FOLDER, H, K, W, pixels, shorter_arms

ROWS = (0, 272, 518, 782, 1024)  # where each row of the sheet begins
WIDE = 256
# The drawing, and where its part of the sheet goes. The 15th, asleep without a bubble, isn't used.
PLACES = {
    "1": (0, 23, 19), "2": (1, 20, 19), "3": (2, 22, 19), "4": (3, 23, 19),
    "5": (4, 26, 37), "6": (5, 22, 37), "7": (6, 26, 37), "8": (7, 27, 37),
    "9": (8, 29, 26), "10": (9, 23, 26), "tada": (10, 23, 24), "12": (11, 11, 26),
    "13": (12, 25, 68), "14": (13, 27, 68), "16": (15, 26, 72),
}
OUTFITS = ("bear-scarf", "bear-bow", "bear-hat", "bear-suit", "bear-black", "bear-black-red", "halloween",
           "leather-jacket")
HOLES = {("bear-hat", "tada"): ((101, 128), (200, 128))}  # paper that shows between the hat and the raised arms
RED = {"bear-hat": (0.82, 0.78, 0.74)}  # its red was lighter than the winter hoods'; this makes it the same
SUITS = ("bear-suit", "bear-black", "bear-black-red", "halloween", "leather-jacket")  # light parts that aren't paper, and arms to leave as drawn
LIFTED = {("halloween", "16"): 37}  # the axe on the floor, which would lie over the badge's title


def near(mask, steps=1):
    """The mask grown by a few pixels."""
    for _ in range(steps):
        grown = mask.copy()
        grown[1:] |= mask[:-1]
        grown[:-1] |= mask[1:]
        grown[:, 1:] |= mask[:, :-1]
        grown[:, :-1] |= mask[:, 1:]
        mask = grown
    return mask


def cut(cell, original, holes=()):
    """The drawing without its background. Both are 300 by 290; the original shows what is outside.
    Without an original, only what touches the edge of the picture is."""
    high, low = cell.max(2), cell.min(2)
    light = (high > 90) & (high - low < 45)      # white, the shadow, and the soft side of the outline
    if original is None:
        outside = np.zeros_like(light)
        for side in (np.s_[0], np.s_[-1], np.s_[:, 0], np.s_[:, -1]):
            outside[side] = light[side]
    else:
        outside = light & ~near(original > 20, 5)
    for x, y in holes:
        outside[y - 1:y + 2, x - 1:x + 2] |= light[y - 1:y + 2, x - 1:x + 2]
    while (grown := near(outside) & light).sum() > outside.sum():
        outside = grown
    edge = outside & near(~outside, 2)
    around = np.where(outside, high, 0)          # how light it is right beside the edge
    for _ in range(3):
        around = np.maximum.reduce([around, *(np.roll(around, s, a) for s in (-1, 1) for a in (0, 1))])
    alpha = np.where(outside, 0.0, 1.0)
    alpha[edge] = np.clip(1 - (high[edge] - 12) / np.maximum(around[edge] - 30, 1), 0, 1)
    colour = np.where(outside[..., None], 0, cell)
    return np.dstack([colour * alpha[..., None], alpha * 255])


def lifted(drawing, by):
    """What lies on its own at the bottom, moved up a little, in front of Byte."""
    there = drawing[..., 3] > 0
    piece = np.zeros_like(there)
    piece[np.nonzero(there.any(1))[0][-1]] = True
    piece &= there
    while (grown := near(piece) & there).sum() > piece.sum():
        piece = grown
    front = np.roll(np.where(piece[..., None], drawing, 0), -by, axis=0)
    return np.where(piece[..., None], 0, drawing) * (1 - front[..., 3:] / 255) + front


def redder(sheet, by):
    """The red parts times by, and what is only a little red a little less, so the edges stay smooth."""
    red = np.clip((sheet[..., 0] - sheet[..., 1:].max(2)) / 70, 0, 1)[..., None]
    return sheet * (1 - (1 - np.array(by)) * red)


def worn(drawing):
    """Where the hood and the scarf are, outline included: shorter arms must not bend those."""
    values = pixels(drawing).astype(int)
    red = near(values[..., :3].max(2) - values[..., :3].min(2) > 45, 4)
    return surface(np.repeat(red[..., None] * 255.0, 4, axis=2), W, H)


def picture(path):
    return pixels(cairo.ImageSurface.create_from_png(str(path)))


def surface(values, width, height):
    out = cairo.ImageSurface(cairo.FORMAT_ARGB32, width, height)
    pixels(out)[:] = np.clip(values + 0.5, 0, 255).astype(np.uint8)
    out.mark_dirty()
    return out


def scaled(image, by, width, height):
    out = cairo.ImageSurface(cairo.FORMAT_ARGB32, width, height)
    c = cairo.Context(out)
    c.scale(by, by)
    c.set_source_surface(image)
    c.get_source().set_filter(cairo.FILTER_BEST)
    c.paint()
    return out


if __name__ == "__main__":
    for outfit in OUTFITS:
        sheet = picture(FOLDER / "sheets" / f"{outfit}.png")[..., 2::-1].astype(float)
        sheet = redder(sheet, RED.get(outfit, (1, 1, 1)))[..., ::-1]
        (FOLDER / outfit).mkdir(exist_ok=True)
        for name, (n, dx, dy) in PLACES.items():
            row, column = divmod(n, 4)
            cell = sheet[ROWS[row]:ROWS[row + 1], column * WIDE:(column + 1) * WIDE]
            page = np.full((H + 90, W + 60, 3), 255.0)   # with room for what sticks out
            page[30 + dy:30 + dy + cell.shape[0], 30 + dx:30 + dx + WIDE] = cell[:H + 60 - dy, :W + 30 - dx]
            suit = outfit in SUITS
            alpha = None if suit else picture(FOLDER / "plain" / f"byte-{name}.png")[..., 3]
            up = LIFTED.get((outfit, name), 0)
            drawing = cut(page[30:-30 if up else -60, 30:-30], alpha, HOLES.get((outfit, name), ()))
            drawing = surface(lifted(drawing, up)[:H] if up else drawing, W, H)
            if suit:
                drawing.write_to_png(str(FOLDER / outfit / f"byte-{name}.png"))
                continue
            big = pixels(scaled(drawing, K, W * K, H * K)).astype(float)
            clothes = pixels(scaled(worn(drawing), K, W * K, H * K))[..., 3:] / 255.0
            big = surface(shorter_arms(big, name) * (1 - clothes) + big * clothes, W * K, H * K)
            scaled(big, 1 / K, W, H).write_to_png(str(FOLDER / outfit / f"byte-{name}.png"))
    print(f"Cut {len(PLACES)} drawings for each of {len(OUTFITS)} outfits.")
