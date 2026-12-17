# /// script
# requires-python = ">=3.11"
# dependencies = ["pillow>=11"]
# ///
"""Put local art references and gameplay captures side by side in a new WebP."""

import argparse
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont, ImageOps


def font(size: int):
    for name in ("Arial Bold.ttf", "DejaVuSans-Bold.ttf"):
        try:
            return ImageFont.truetype(name, size)
        except OSError:
            pass
    return ImageFont.load_default(size)


def thumbnail(path: str) -> Image.Image:
    with Image.open(path) as image:
        image = ImageOps.exif_transpose(image)
        image.thumbnail((680, 480), Image.Resampling.LANCZOS)
        return image.convert("RGBA")


def comparison(pairs: list[list[str]]) -> Image.Image:
    heading, label = font(29), font(20)
    rows = []
    for title, left, right in pairs:
        if heading.getlength(title) > 1290:
            raise ValueError(f"shorten the shot label: {title}")
        a, b = thumbnail(left), thumbnail(right)
        rows.append((title, a, b, max(a.height, b.height)))

    sheet = Image.new("RGB", (1440, 24 + sum(h + 112 for _, _, _, h in rows)), "#111920")
    draw = ImageDraw.Draw(sheet)
    y = 0
    for number, (title, a, b, height) in enumerate(rows, start=1):
        draw.text((32, y + 22), f"{number:02}", fill="#FFBF69", font=heading)
        draw.text((90, y + 22), title, fill="#F1F5F7", font=heading)
        for x, image, text in ((32, a, "ART REFERENCE"), (728, b, "GAME CAPTURE")):
            draw.text((x, y + 65), text, fill="#8AD7D2", font=label)
            top = y + 98
            draw.rectangle((x, top, x + 679, top + height - 1), fill="#080E14")
            pos = x + (680 - image.width) // 2, top + (height - image.height) // 2
            sheet.paste(image, pos, image)
        y += height + 112
    return sheet


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", required=True, type=Path)
    parser.add_argument("--pair", action="append", nargs=3, required=True,
                        metavar=("SHOT", "REFERENCE", "CAPTURE"))
    args = parser.parse_args()
    if args.out.suffix.lower() != ".webp" or args.out.exists():
        parser.error("choose a new .webp output path")
    if len(args.pair) > 24:
        parser.error("use at most 24 pairs per sheet")
    try:
        sheet = comparison(args.pair)
        with args.out.open("xb") as output:
            sheet.save(output, "WEBP", quality=91, method=5)
    except (OSError, ValueError, Image.DecompressionBombError) as exc:
        parser.error(str(exc))


if __name__ == "__main__":
    main()
