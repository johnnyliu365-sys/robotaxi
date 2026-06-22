from __future__ import annotations

import argparse
from pathlib import Path

from PIL import Image


DENSITIES = {
    "mipmap-mdpi": 48,
    "mipmap-hdpi": 72,
    "mipmap-xhdpi": 96,
    "mipmap-xxhdpi": 144,
    "mipmap-xxxhdpi": 192,
}


def square_crop(image: Image.Image) -> Image.Image:
    width, height = image.size
    size = min(width, height)
    left = (width - size) // 2
    top = (height - size) // 2
    return image.crop((left, top, left + size, top + size))


def save_resized(source: Image.Image, target: Path, size: int) -> None:
    target.parent.mkdir(parents=True, exist_ok=True)
    resized = source.resize((size, size), Image.Resampling.LANCZOS)
    resized.save(target, "PNG", optimize=True)


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--source", required=True)
    parser.add_argument("--res", required=True)
    args = parser.parse_args()

    source_path = Path(args.source)
    res_dir = Path(args.res)
    image = square_crop(Image.open(source_path).convert("RGBA"))

    drawable_nodpi = res_dir / "drawable-nodpi"
    drawable_nodpi.mkdir(parents=True, exist_ok=True)
    image.resize((432, 432), Image.Resampling.LANCZOS).save(
        drawable_nodpi / "rtx_helper_icon_v2.png",
        "PNG",
        optimize=True,
    )

    for folder, size in DENSITIES.items():
        launcher_webp = res_dir / folder / "ic_launcher.webp"
        launcher_round_webp = res_dir / folder / "ic_launcher_round.webp"
        if launcher_webp.exists():
            launcher_webp.unlink()
        if launcher_round_webp.exists():
            launcher_round_webp.unlink()

        save_resized(image, res_dir / folder / "ic_launcher.png", size)
        save_resized(image, res_dir / folder / "ic_launcher_round.png", size)

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
