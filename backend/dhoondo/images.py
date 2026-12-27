"""Checks and cleans photos from strangers before anything else touches them."""

import io
import warnings

from PIL import Image, ImageOps

MAX_BYTES = 8 * 1024 * 1024
MAX_PIXELS = 40_000_000
WORKING_SIZE = 1024
FORMATS = ("JPEG", "PNG", "WEBP")

Box = tuple[float, float, float, float]


class BadImage(ValueError):
    """The upload can't be used. The message is safe to show to the user."""


def load_photo(data: bytes) -> Image.Image:
    if len(data) > MAX_BYTES:
        raise BadImage("That photo is larger than 8 MB. Please choose a smaller one.")
    try:
        with warnings.catch_warnings():
            warnings.simplefilter("error", Image.DecompressionBombWarning)
            image = Image.open(io.BytesIO(data), formats=FORMATS)
            # The size comes from the header, so this rejects huge images before decoding them.
            if image.width * image.height > MAX_PIXELS:
                raise BadImage("That photo has too many pixels. Please choose a smaller one.")
            image.draft("RGB", (WORKING_SIZE, WORKING_SIZE))
            image = ImageOps.exif_transpose(image)
            image.thumbnail((WORKING_SIZE, WORKING_SIZE))
            image = flatten(image)
    except BadImage:
        raise
    except Exception as error:
        raise BadImage("That file isn't a photo we can read. Use a JPG, PNG or WebP.") from error
    if min(image.size) < 32:
        raise BadImage("That photo is too small to search with.")
    return image


def flatten(image: Image.Image) -> Image.Image:
    """Puts transparent images on white, the background most product photos use."""
    if image.mode in ("RGBA", "LA", "PA") or "transparency" in image.info:
        rgba = image.convert("RGBA")
        canvas = Image.new("RGBA", rgba.size, "white")
        return Image.alpha_composite(canvas, rgba).convert("RGB")
    return image.convert("RGB")


def crop(image: Image.Image, box: Box | None, margin: float = 0.04) -> Image.Image:
    """Cuts out `box`, given as fractions (left, top, right, bottom), with a little room."""
    if box is None:
        return image
    left, top, right, bottom = box
    width, height = image.size
    pixels = (
        round(max(0.0, left - margin) * width),
        round(max(0.0, top - margin) * height),
        round(min(1.0, right + margin) * width),
        round(min(1.0, bottom + margin) * height),
    )
    if pixels[2] - pixels[0] < 16 or pixels[3] - pixels[1] < 16:
        return image
    return image.crop(pixels)


def square(image: Image.Image) -> Image.Image:
    """Adds white on the right or bottom, so the photo keeps its shape inside a square."""
    side = max(image.size)
    canvas = Image.new("RGB", (side, side), "white")
    canvas.paste(image)
    return canvas


def from_square(box: Box, size: tuple[int, int]) -> Box:
    """Turns fractions of the square back into fractions of the original photo."""
    side = max(size)
    across, down = side / size[0], side / size[1]
    left, top, right, bottom = box
    return min(left * across, 1), min(top * down, 1), min(right * across, 1), min(bottom * down, 1)


def to_jpeg(image: Image.Image, size: int = 768) -> bytes:
    """Re-encodes from pixels, so location and other hidden photo data never leave the server."""
    copy = image.copy()
    copy.thumbnail((size, size))
    clean = Image.new("RGB", copy.size)
    clean.paste(copy)
    buffer = io.BytesIO()
    clean.save(buffer, "JPEG", quality=85)
    return buffer.getvalue()
