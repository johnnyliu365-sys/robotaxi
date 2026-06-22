from __future__ import annotations

import argparse
from pathlib import Path

from PIL import Image, ImageEnhance, ImageFilter


def square_crop(image: Image.Image) -> Image.Image:
    width, height = image.size
    size = min(width, height)
    left = (width - size) // 2
    top = (height - size) // 2
    return image.crop((left, top, left + size, top + size))


def make_banner(source: Image.Image, width: int = 1600, height: int = 720) -> Image.Image:
    square = square_crop(source).convert("RGBA")

    background = square.resize((width, width), Image.Resampling.LANCZOS)
    top = (background.height - height) // 2
    background = background.crop((0, top, width, top + height))
    background = background.filter(ImageFilter.GaussianBlur(radius=18))
    background = ImageEnhance.Brightness(background).enhance(0.38)

    icon_size = int(height * 0.96)
    foreground = square.resize((icon_size, icon_size), Image.Resampling.LANCZOS)
    x = (width - icon_size) // 2
    y = (height - icon_size) // 2
    background.alpha_composite(foreground, (x, y))
    return background


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--source", required=True)
    parser.add_argument("--target", required=True)
    args = parser.parse_args()

    source = Image.open(Path(args.source))
    target = Path(args.target)
    target.parent.mkdir(parents=True, exist_ok=True)
    make_banner(source).save(target, "PNG", optimize=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
