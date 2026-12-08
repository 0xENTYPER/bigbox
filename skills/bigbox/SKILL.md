---
name: bigbox
description: Puts any app, product or side project in a 90s big-box software package and renders it as a spinning 3D box: front cover, back cover with screenshots, spines, shelf wear, soft shadow. Exports MP4, GIF, a still and the flat cover art. Use when someone asks for "box art", a "big box", a "retro box" or "physical edition" of their app, a "90s software box", a fun launch visual or product shot for an app, or says "put my app in a box".
---

# bigbox

Give it an icon and a name. Get a boxed edition: designed cover, back of the box, spines, and a 3D turntable.

One script, `scripts/bigbox.py` (Python 3, Pillow, NumPy; ffmpeg only for MP4). Fonts are bundled in `fonts/`. No 3D engine, no image generator, no API key.

If Pillow or NumPy is missing, install with `python3 -m pip install pillow numpy` (not bare `pip`, which many Macs do not have). If pip reports an externally managed environment, create a virtual environment first: `python3 -m venv .venv && source .venv/bin/activate`.

## Workflow

1. **Collect what exists.** If the user gave an App Store link, use "From an App Store link" below. Otherwise find the app icon (required). If there are screenshots, a wordmark logo, a tagline, a feature list, take them from the project: an Xcode asset catalog, fastlane metadata, the README, the store listing.
2. **Write `box.json`** next to the images (see "The spec"). Use the real facts of the app. Do not invent reviews, ratings, awards or numbers.
3. **Render a still first** and look at it:
   ```bash
   python3 scripts/bigbox.py box.json box.png --flat front.png --flat-back back.png
   ```
4. **Fix the copy, then render the loop:**
   ```bash
   python3 scripts/bigbox.py box.json box.mp4 box.gif
   ```

## From an App Store link

When the app is already on the App Store and its files are not at hand, pass the link instead of a `box.json`:

```bash
python3 scripts/bigbox.py https://apps.apple.com/us/app/name/id123456789 box.png --dir mybox
```

This downloads the public listing (icon, up to three screenshots, name, description, age rating, minimum iOS, size, languages) into `mybox/`, writes `mybox/box.json` from it, and renders. A bare numeric id works too. The country in the link picks the store.

The generated copy is a first draft cut from the listing. Always open `mybox/box.json`, read it against the still, and fix it: shorten the name, write a real tagline, pick better features. Then render again from the JSON:

```bash
python3 scripts/bigbox.py mybox/box.json box.mp4
```

What the draft does and does not do:

- The sticker is the language count when there are five or more, otherwise `FREE DOWNLOAD` for a free app, otherwise the release year. It never uses ratings or review counts.
- Features come from short bullet lines in the description. If there are none, it falls back to the store categories: replace those.
- It needs network access. If the fetch fails, write `box.json` by hand.
- Boxing someone else's app uses their icon and screenshots. That is fine for a joke post; say whose app it is, and do not present the box as official or as a product.

## The spec

Only `name` and `icon` are required. Paths are relative to the JSON file.

```json
{
  "name": "POM",
  "tagline": "Habits with a fluffy friend",
  "publisher": "ENTYPER",
  "year": 2026,
  "icon": "icon.png",
  "logo": "logo.png",
  "sticker": "18\nLANGUAGES",
  "age": "4+",
  "blurb": "Raise Pom by showing up every day. Every habit you check off earns coins for skins, hats and a cozy room.",
  "features": ["Home Screen widget", "Streaks and reminders", "Steps from Apple Health"],
  "screenshots": ["shot1.png", "shot2.png", "shot3.png"],
  "requirements": "iPhone with iOS 17 or later. A habit you keep putting off.",
  "palette": ["#ffd23f", "#4a7dff", "#ff78c4"]
}
```

| Key | Where it goes | Notes |
| --- | --- | --- |
| `name` | Title on the front, spines, top | Drawn in heavy display type unless `logo` is given. Keep it under about 14 characters. |
| `icon` | Tilted sticker on the front, top of the spines | Square PNG, 512 px or larger. |
| `logo` | Replaces the drawn title | Transparent PNG wordmark. Use it when the app has one. |
| `art` | Replaces the icon sticker | Transparent PNG of a character or object. |
| `tagline` | Ribbon on the front, headline on the back | Under about 32 characters. |
| `sticker` | Starburst on the front | Two short lines split by `\n`: a number, then a word. One true fact. |
| `features` | Strip on the front (first three), list on the back (first four) | Short phrases. The front uses the text before any comma or colon. |
| `blurb` | Paragraph on the back | Up to about 220 characters. |
| `screenshots` | Tilted cards on the back | Up to three. Portrait works best. |
| `requirements` | Box on the back | One or two sentences. A dry joke fits the genre. |
| `age` | Badge on the front | For example `4+`. Leave out if unknown. |
| `publisher`, `year` | Top band, spine, small print | |
| `palette` | Sticker and ribbon, background, accents | Three hex colours. Leave out to pick them from the icon. |

## Options

| Option | Use |
| --- | --- |
| `--theme` | Backdrop: `studio` (purple, default), `paper` (light), `sunset`. |
| `--size` | Frame size in pixels, default 640. Use 1080 for a video post. |
| `--seconds`, `--fps` | Length of one full turn, default 6 seconds at 24 fps. |
| `--yaw` | Angle of the still and start of the loop. Default -28 shows the front and one spine. About 205 shows the back. |
| `--flat`, `--flat-back` | Save the flat front and back covers as PNG. |

Output extension picks the format: `.mp4` (plays the turn twice), `.gif`, `.png`. With no output files it writes `box.png` and `box.mp4` next to the box.json (`box.gif` when ffmpeg is missing).

## Writing the box

The genre is the joke. The copy should read like a real 1996 box and stay true to the app.

- **Sticker**: the one number the app can honestly claim. `18 LANGUAGES`, `0 ADS`, `1 DEVELOPER`.
- **Tagline**: what the app does, as a promise. Not a slogan about the box.
- **Requirements**: the real platform line first, then one dry line. "iPhone with iOS 17 or later. A habit you keep putting off."
- **Features**: nouns, not sentences.
- Never write review quotes, star ratings, awards, sales numbers or "as seen on" lines. The box is playful; the facts on it are real.

## Checks before you say it is done

- You looked at the still and both flat covers. No text is cut off or overlapping.
- The title is readable on the spine in the 3D view.
- Every claim on the box is true of the app.
- If colours clash, pass a `palette` instead of relying on the icon.
- The GIF is large (photographic frames). For a README use `--size 420 --fps 15`; for social posts use the MP4.

## Limits

- One box shape (a classic big box) and one cover layout.
- Latin text only in the bundled display fonts.
- The box art is original packaging in a retro style. It does not copy any real publisher's box, logo or rating mark, and it should not be presented as a real physical product for sale.
