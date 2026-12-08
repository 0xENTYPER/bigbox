#!/usr/bin/env python3
"""Rebuild the README media from the two examples.

    python3 tools/make_media.py
"""
import json
import os
import sys

from PIL import Image

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "skills", "bigbox", "scripts"))
import bigbox as b  # noqa: E402


def faces(name):
    base = os.path.join(ROOT, "examples", name)
    with open(os.path.join(base, "box.json")) as f:
        return b.build_faces(json.load(f), base)


if __name__ == "__main__":
    os.makedirs(os.path.join(ROOT, "media"), exist_ok=True)
    pom, crop = faces("pom"), faces("crop-circles")
    b.save_gif(b.spin(pom, 84, 420, "studio"), os.path.join(ROOT, "media", "pom.gif"), 14)
    shots = [b.render(pom, -28, 520, ss=3), b.render(pom, 205, 520, ss=3), b.render(crop, -28, 520, ss=3)]
    row = Image.new("RGB", (520 * 3, 520))
    for i, im in enumerate(shots):
        row.paste(im, (i * 520, 0))
    row.save(os.path.join(ROOT, "media", "gallery.jpg"), quality=90)
    flat = Image.new("RGB", (b.FW * 2 + 40, b.FH), (24, 18, 40))
    flat.paste(pom["front"].convert("RGB"), (0, 0))
    flat.paste(pom["back"].convert("RGB"), (b.FW + 40, 0))
    flat.resize((flat.width // 2, flat.height // 2), Image.LANCZOS).save(os.path.join(ROOT, "media", "flat.jpg"), quality=90)
    print("wrote media/pom.gif, media/gallery.jpg, media/flat.jpg")
