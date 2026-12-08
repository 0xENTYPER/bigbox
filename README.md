# bigbox

An agent skill that puts any app in a 90s big-box software package and spins it in 3D. By [ENTYPER](https://entyper.dev) · [@entyper on X](https://x.com/entyper).

<img src="media/pom.gif" width="420" alt="A 90s style software box for the app POM turning on a purple studio floor">

Give it an icon and a name. It designs the front cover, writes the back of the box, adds shelf wear, and renders a turntable.

Works with Claude Code, Codex, Cursor, OpenCode, Gemini CLI and any agent that reads `SKILL.md`.

## Install

```bash
npx skills add 0xENTYPER/bigbox
```

Add `-g` to install for every project, or `-a claude-code` (or `codex`, `cursor`, ...) to pick an agent. Uses the [skills CLI](https://github.com/vercel-labs/skills).

Or copy `skills/bigbox` into your agent's skills folder (`~/.claude/skills/` for Claude Code, `~/.agents/skills/` for most others).

Needs Python 3 with Pillow and NumPy. ffmpeg only if you want MP4. Fonts are bundled. No 3D engine, no image generator, no API key.

```bash
python3 -m venv .venv && source .venv/bin/activate   # optional, keeps it out of your system Python
python3 -m pip install pillow numpy
```

## Use

Open your app's project and ask your agent:

- "Put my app in a big box."
- "Make a big box for this app: https://apps.apple.com/..."
- "Make 90s box art for this app and give me a video for the launch post."
- "Make a boxed edition of this side project, back cover included."

The agent finds the icon, screenshots and feature list in your project, writes the box copy from the real facts, and renders it.

## Or just paste a link

```bash
python3 skills/bigbox/scripts/bigbox.py https://apps.apple.com/us/app/name/id123456789 box.mp4
```

It pulls the icon, screenshots and listing text from the App Store, drafts the box copy from them, and renders. Edit the generated `box.json` to fix the copy, then render again.

Boxing an app that is not yours uses its icon and screenshots, which belong to its developer. Keep it to jokes and fan posts, say whose app it is, and do not pass the box off as official.

## What you get

![Front of the POM box, back of the POM box, and a second box for a browser toy](media/gallery.jpg)

- **Front**: title or your wordmark, the icon as a fat sticker, a starburst with one honest number, tagline ribbon, feature strip.
- **Back**: headline, blurb, up to three screenshots, feature list, system requirements, a barcode that scans as nothing.
- **Spines, top and bottom**, scuffed edges and paper grain.
- **3D turntable** with shrink-wrap glare and a soft shadow, as MP4, GIF or a still.
- **Flat covers** as PNG:

![Flat front and back covers of the POM box](media/flat.jpg)

Colours come from the icon unless you pass your own.

## Run it yourself

```bash
python3 skills/bigbox/scripts/bigbox.py examples/pom/box.json pom.mp4 pom.gif pom.png
```

The whole box is one JSON file. Only `name` and `icon` are required:

```json
{
  "name": "POM",
  "tagline": "Habits with a fluffy friend",
  "publisher": "ENTYPER",
  "icon": "icon.png",
  "sticker": "18\nLANGUAGES",
  "features": ["Home Screen widget", "Streaks and reminders", "Steps from Apple Health"],
  "screenshots": ["shot1.png", "shot2.png", "shot3.png"],
  "requirements": "iPhone with iOS 17 or later. A habit you keep putting off."
}
```

Options: `--theme studio|paper|sunset`, `--size`, `--seconds`, `--yaw`, `--flat`, `--flat-back`. Every key and option is described in [`skills/bigbox/SKILL.md`](skills/bigbox/SKILL.md).

## One rule

The box is a joke; the facts on it are not. The skill tells the agent to use real numbers and never to invent reviews, ratings or awards.

## Limits

- One box shape and one cover layout.
- Latin text only in the bundled display fonts.
- This is original retro-style packaging. It copies no real publisher's box, logo or rating mark, and it is not a physical product.

## Test

```bash
python3 tests/check.py        # prints ok
python3 tools/make_media.py   # rebuilds the images above
```

## Credits

Fonts: Anton, Archivo Black and DM Sans, under the SIL Open Font License (texts in `skills/bigbox/fonts/`). POM artwork in `examples/pom` belongs to its app and is here as a demo.

## License

MIT for the code.
