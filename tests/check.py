#!/usr/bin/env python3
"""Self-check for the bigbox skill. Prints "ok" when everything holds.

    python3 tests/check.py
"""
import json
import os
import sys
import tempfile

import numpy as np
from PIL import Image, ImageDraw

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "skills", "bigbox", "scripts"))
import bigbox as b  # noqa: E402

with tempfile.TemporaryDirectory() as tmp:
    j = lambda n: os.path.join(tmp, n)
    icon = Image.new("RGB", (512, 512), (30, 160, 120))
    d = ImageDraw.Draw(icon)
    d.ellipse([120, 120, 392, 392], fill=(250, 220, 60))
    icon.save(j("icon.png"))
    Image.new("RGB", (300, 650), (240, 240, 250)).save(j("shot.png"))

    # 1. the smallest possible spec works, and so does a full one
    minimal = {"name": "Tiny", "icon": "icon.png"}
    full = {"name": "A Very Long App Name Indeed", "tagline": "Does the thing you wanted, every day", "publisher": "Someone", "year": 2026,
            "icon": "icon.png", "sticker": "0\nADS", "age": "4+", "blurb": "Words " * 60, "features": ["One: detail", "Two, more", "Three", "Four", "Five"],
            "screenshots": ["shot.png", "shot.png", "shot.png"], "requirements": "A phone and some patience."}
    for spec in (minimal, full):
        faces = b.build_faces(spec, tmp)
        assert faces["front"].size == (b.FW, b.FH) and faces["back"].size == (b.FW, b.FH)
        assert faces["left"].size == (b.FD, b.FH) and faces["top"].size == (b.FW, b.FD)
        assert len(faces["palette"]) == 3

    # 2. colours come from the icon when no palette is given, and a given palette is used as is
    pal = b.palette_from(icon.convert("RGBA"))
    import colorsys
    assert all(colorsys.rgb_to_hsv(*(x / 255 for x in col))[1] > 0.3 for col in pal), "picked colours should be vivid"
    dull = Image.new("RGBA", (64, 64), (150, 140, 110, 255))
    ImageDraw.Draw(dull).rectangle([0, 0, 20, 20], fill=(30, 90, 230, 255))
    assert b.palette_from(dull)[1][2] > 180, "a small vivid area should beat a large dull one for the background"
    assert b.build_faces({**minimal, "palette": ["#ff0000", "#00ff00", "#0000ff"]}, tmp)["palette"][0] == (255, 0, 0)
    grey = Image.new("RGBA", (64, 64), (128, 128, 128, 255))
    assert len(b.palette_from(grey)) == 3, "a colourless icon still needs a palette"

    # 3. the box stays inside the frame at every angle and shows the right faces
    faces = b.build_faces(full, tmp)
    for yaw in range(0, 360, 15):
        pts = b.corners_2d(yaw, 320)
        assert all(6 < x < 314 and 6 < y < 314 for x, y in pts), f"box clipped at {yaw}"
        spanx = max(x for x, _ in pts) - min(x for x, _ in pts)
        spany = max(y for _, y in pts) - min(y for _, y in pts)
        assert spany > 0.55 * 320 and spanx > 0.1 * 320, f"box too small at {yaw}"
    bg = np.asarray(b.backdrop((320, 320), "studio").convert("RGB")).astype(int)
    fr = np.asarray(b.render(faces, -28, 320, "studio", ss=1)).astype(int)
    assert (np.abs(fr - bg).sum(axis=2) > 60).sum() > 8000, "box missing from the frame"
    front, back = b.render(faces, 0, 320, ss=1), b.render(faces, 180, 320, ss=1)
    assert np.abs(np.asarray(front).astype(int) - np.asarray(back).astype(int)).mean() > 4, "front and back should differ"

    # 4. the turn is seamless and the homography lands corners where asked
    assert np.array_equal(np.asarray(b.render(faces, -28, 200, ss=1)), np.asarray(b.render(faces, 332, 200, ss=1)))
    dst, src = [(10, 20), (210, 40), (190, 260), (30, 240)], [(0, 0), (100, 0), (100, 100), (0, 100)]
    c = b.homography(dst, src)
    for (x, y), (u, v) in zip(dst, src):
        w = c[6] * x + c[7] * y + 1
        assert abs((c[0] * x + c[1] * y + c[2]) / w - u) < 1e-6 and abs((c[3] * x + c[4] * y + c[5]) / w - v) < 1e-6

    # 5. command line: every output type
    with open(j("box.json"), "w") as f:
        json.dump(full, f)
    out, sys.stdout = sys.stdout, open(os.devnull, "w")
    try:
        b.main([j("box.json"), j("a.png"), j("a.gif"), "--flat", j("f.png"), "--flat-back", j("fb.png"), "--size", "200", "--seconds", "0.5", "--fps", "8", "--theme", "paper"])
    finally:
        sys.stdout.close(); sys.stdout = out
    assert Image.open(j("a.png")).size == (200, 200) and Image.open(j("f.png")).size == (b.FW, b.FH) and Image.open(j("fb.png")).size == (b.FW, b.FH)
    g = Image.open(j("a.gif"))
    assert g.n_frames == 4 and g.info.get("loop") == 0


    # 6. from an App Store link: parsing, spec building and fetching, all without the network
    assert b.parse_app_ref("https://apps.apple.com/pl/app/some-app/id1234567890?l=pl") == ("1234567890", "pl")
    assert b.parse_app_ref("1234567890") == ("1234567890", "us")
    listing = {"trackName": "Mochi - Habit Tracker & Pet", "sellerName": "Some Dev", "trackContentRating": "4+", "minimumOsVersion": "18.6",
               "formattedPrice": "Free", "price": 0.0, "fileSizeBytes": "134260736", "releaseDate": "2026-03-10T07:00:00Z",
               "primaryGenreName": "Health & Fitness", "genres": ["Health & Fitness", "Lifestyle"], "languageCodesISO2A": ["EN"],
               "artworkUrl512": "https://example.test/icon/512x512bb.jpg", "trackViewUrl": "https://apps.apple.com/us/app/mochi/id1?uo=4",
               "screenshotUrls": ["https://example.test/a/320x480bb.jpg", "https://example.test/b/320x480bb.jpg"],
               "description": "Build real habits. Raise a happy pet.\n\nYour pet eats, plays and levels up every time you finish a habit, so showing up feels like it matters.\n\n• Daily streaks\n• Home Screen widget\n- Dress your pet\nSubscribe today!"}
    sp = b.spec_from_app(listing)
    assert sp["name"] == "Mochi" and sp["tagline"] == "Habit Tracker & Pet" and sp["publisher"] == "Some Dev"
    assert sp["sticker"] == "FREE\nDOWNLOAD" and sp["age"] == "4+" and sp["year"] == 2026
    assert sp["features"][:3] == ["Daily streaks", "Home Screen widget", "Dress your pet"], sp["features"]
    assert sp["requirements"] == "iPhone with iOS 18.6 or later. 134 MB of free space." and sp["source"].endswith("/id1")
    assert b.spec_from_app({**listing, "languageCodesISO2A": list("ABCDEFG")})["sticker"] == "7\nLANGUAGES"
    assert b.spec_from_app({"trackName": "Solo"})["name"] == "Solo"
    tm = b.spec_from_app({"trackName": "Plants\u2122: Again\u00ae"})
    assert tm["name"] == "Plants" and tm["tagline"] == "Again", "trademark signs should not reach the cover"
    assert b._sized("https://x.test/a/320x480bb.jpg", "600x1300bb.jpg") == "https://x.test/a/600x1300bb.jpg"
    asked = []

    def fake_get(url, timeout=30):
        asked.append(url)
        if "lookup" in url:
            return json.dumps({"resultCount": 1, "results": [listing]}).encode()
        buf = __import__("io").BytesIO()
        (icon if "icon" in url else Image.new("RGB", (300, 650), (200, 220, 250))).save(buf, "PNG")
        return buf.getvalue()
    path = b.fetch_app("https://apps.apple.com/us/app/mochi/id6759009775", j("fetched"), get=fake_get)
    got = json.load(open(path))
    assert got["screenshots"] == ["shot1.png", "shot2.png"] and os.path.exists(j("fetched/icon.png"))
    assert "id=6759009775" in asked[0] and "country=us" in asked[0] and any("1024x1024bb.png" in u for u in asked)
    assert b.build_faces(got, j("fetched"))["front"].size == (b.FW, b.FH)
    assert b.fetch_app.__defaults__[0] is b._get

print("ok")
