import io

import pytest
from conftest import photo_bytes
from PIL import Image

from dhoondo.images import MAX_BYTES, BadImage, crop, from_square, load_photo, square, to_jpeg


@pytest.mark.parametrize("kind", ["JPEG", "PNG", "WEBP"])
def test_reads_common_photos_and_shrinks_them(kind):
    assert load_photo(photo_bytes(size=(3000, 2000), kind=kind)).size == (1024, 683)


@pytest.mark.parametrize(
    ("data", "message"),
    [
        (b"not a photo", "isn't a photo"),
        (b"", "isn't a photo"),
        (photo_bytes()[:200], "isn't a photo"),
        (photo_bytes(kind="GIF"), "isn't a photo"),
        (photo_bytes(size=(8, 8)), "too small"),
        (b"x" * (MAX_BYTES + 1), "larger than 8 MB"),
        (photo_bytes(size=(9000, 9000), kind="PNG"), "too many pixels"),
    ],
    ids=["text", "empty", "cut off", "gif", "tiny", "heavy", "pixel bomb"],
)
def test_refuses_what_it_cannot_use(data, message):
    with pytest.raises(BadImage, match=message):
        load_photo(data)


def test_a_sideways_phone_photo_is_turned_upright():
    exif = Image.Exif()
    exif[0x0112] = 6
    assert load_photo(photo_bytes(size=(400, 200), exif=exif)).size == (200, 400)


def test_see_through_images_get_a_white_background():
    buffer = io.BytesIO()
    Image.new("RGBA", (100, 100), (0, 0, 0, 0)).save(buffer, "PNG")
    assert load_photo(buffer.getvalue()).getpixel((50, 50)) == (255, 255, 255)


def test_location_never_leaves_the_server():
    exif = Image.Exif()
    exif[0x8825] = {1: "N", 2: (31.0, 31.0, 0.0)}
    data = photo_bytes(exif=exif)
    assert Image.open(io.BytesIO(data)).getexif()
    assert not Image.open(io.BytesIO(to_jpeg(load_photo(data)))).getexif()


def test_crop_adds_a_margin_and_stays_inside():
    image = Image.new("RGB", (100, 200))
    assert crop(image, (0.5, 0.5, 0.8, 0.8)).size == (38, 76)
    assert crop(image, (0.0, 0.0, 1.0, 1.0)).size == (100, 200)
    assert crop(image, (0.5, 0.5, 0.5, 0.5), margin=0).size == (100, 200)
    assert crop(image, None) is image


@pytest.mark.parametrize("size", [(300, 600), (600, 300), (400, 400)])
def test_boxes_survive_the_trip_through_a_square(size):
    assert square(Image.new("RGB", size)).size == (max(size), max(size))
    side, box = max(size), (0.1, 0.2, 0.5, 0.9)
    in_square = tuple(v * size[i % 2] / side for i, v in enumerate(box))
    assert from_square(in_square, size) == pytest.approx(box)


def test_a_box_reaching_into_the_white_edge_is_trimmed():
    assert from_square((0, 0, 1, 1), (300, 600)) == (0, 0, 1, 1)
