"""Packs the pictures of Byte for the badge, one byte.npz for each outfit.

Run with the system's Python (it needs cairo and numpy): /usr/bin/python3 tools/make_byte.py
"""
from pathlib import Path

import cairo
import numpy as np

ART = Path(__file__).resolve().parents[1] / "assets" / "byte"
for folder in (ART, *(ART / name for name in ("bear-scarf", "bear-bow", "bear-hat", "bear-suit", "bear-black", "bear-black-red", "halloween",
                                              "leather-jacket"))):
    packed = {}
    for path in sorted(folder.glob("byte-*.png")):
        drawing = cairo.ImageSurface.create_from_png(str(path))
        pixels = np.ndarray((drawing.get_height(), drawing.get_stride() // 4, 4), np.uint8, drawing.get_data())
        packed[path.stem] = pixels[:, :300, [2, 1, 0, 3]].copy()  # red, green, blue (times alpha), alpha
    np.savez_compressed(folder / "byte.npz", **packed)
