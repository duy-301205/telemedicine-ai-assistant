import hashlib
from io import BytesIO

import pytest
from PIL import Image, PngImagePlugin
from starlette.datastructures import Headers
from starlette.exceptions import HTTPException

from app.modules.xray import validation


def png_bytes(color=120, size=(3, 2)):
    with Image.new("L", size, color) as image:
        target = BytesIO()
        image.save(target, format="PNG")
        return target.getvalue()


def normalize(data):
    digest = hashlib.sha256(data).hexdigest()
    output = BytesIO()
    metadata = validation.normalize(data, digest, output)
    png = output.getvalue()
    assert metadata.source_sha256 == digest
    assert metadata.stored_sha256 == hashlib.sha256(png).hexdigest()
    assert metadata.stored_size_bytes == len(png)
    return metadata, Image.open(BytesIO(png))


@pytest.mark.parametrize(
    "orientation,dimensions", [(2, (3, 2)), (6, (2, 3)), (8, (2, 3))]
)
def test_jpeg_orientation_without_preserving_exif(orientation, dimensions):
    output = BytesIO()
    with Image.new("RGB", (3, 2), "red") as image:
        image.putpixel((0, 0), (0, 0, 255))
        exif = image.getexif()
        exif[274] = orientation
        exif[315] = "SYNTHETIC-METADATA"
        image.save(output, "JPEG", exif=exif)
    data = output.getvalue()
    metadata, result = normalize(data)
    with result, Image.open(BytesIO(data)) as source:
        from PIL import ImageOps

        expected = ImageOps.exif_transpose(source)
        assert list(result.get_flattened_data()) == list(expected.get_flattened_data())
        assert result.info == {}
        assert result.size == dimensions
    assert metadata.source_orientation == orientation
    assert metadata.source_media_type == "image/jpeg"
    assert metadata.source_sha256 != metadata.stored_sha256


def test_grayscale_16_bit_and_palette_alpha_preserved():
    with Image.new("I;16", (2, 1)) as image:
        image.putdata([1000, 56000])
        info = PngImagePlugin.PngInfo()
        info.add_text("Author", "SYNTHETIC-METADATA", zip=True)
        buffer = BytesIO()
        image.save(buffer, "PNG", pnginfo=info, transparency=1000)
        _, decoded = normalize(buffer.getvalue())
        with decoded:
            assert decoded.get_flattened_data() == image.get_flattened_data()
            assert decoded.info == {"transparency": 1000}

    with Image.new("P", (1, 1)) as image:
        image.putpalette([9, 8, 7] + [0] * 765)
        buffer = BytesIO()
        image.save(buffer, "PNG", transparency=0)
        _, decoded = normalize(buffer.getvalue())
        with decoded:
            assert decoded.mode == "RGBA"
            assert decoded.getpixel((0, 0)) == (9, 8, 7, 0)


@pytest.mark.parametrize("size", [(8193, 1), (4097, 4096)])
def test_dimension_and_pixel_limits(size):
    with pytest.raises(HTTPException) as error:
        normalize(png_bytes(size=size))
    assert error.value.detail == "XRAY_PIXEL_LIMIT"


def test_invalid_formats_truncation_apng_and_output_limit(monkeypatch):
    buffer = BytesIO()
    with Image.new("RGB", (4, 4)) as image:
        image.save(
            buffer,
            "PNG",
            save_all=True,
            append_images=[Image.new("RGB", (4, 4), "red")],
        )
        animation = buffer.getvalue()
        buffer = BytesIO()
        image.save(buffer, "JPEG")
    for content, code in (
        (b"", "INVALID_XRAY_IMAGE"),
        (b"GIF89a", "UNSUPPORTED_XRAY_FORMAT"),
        (png_bytes()[:-10], "INVALID_XRAY_IMAGE"),
        (buffer.getvalue()[:-10], "INVALID_XRAY_IMAGE"),
        (animation, "UNSUPPORTED_XRAY_FORMAT"),
    ):
        with pytest.raises(HTTPException) as error:
            normalize(content)
        assert error.value.detail == code

    monkeypatch.setattr(validation, "MAX_STORED_BYTES", 32)
    with pytest.raises(HTTPException) as error:
        normalize(png_bytes())
    assert error.value.detail == "INVALID_XRAY_IMAGE"


def test_pillow_bomb_and_compressed_metadata_limits(monkeypatch):
    data = png_bytes(size=(10, 10))
    with monkeypatch.context() as patch:
        patch.setattr(Image, "MAX_IMAGE_PIXELS", 10)
        with pytest.raises(HTTPException) as error:
            normalize(data)
        assert error.value.detail == "XRAY_PIXEL_LIMIT"
    with Image.new("L", (2, 2)) as image:
        payload = PngImagePlugin.PngInfo()
        payload.add_text(
            "Author", "x" * (validation.MAX_PNG_METADATA_CHUNK_BYTES + 1), zip=True
        )
        dest = BytesIO()
        image.save(dest, "PNG", pnginfo=payload)
    with pytest.raises(HTTPException) as error:
        normalize(dest.getvalue())
    assert error.value.detail == "INVALID_XRAY_IMAGE"


@pytest.mark.parametrize(
    ("values", "code"),
    [
        ({"x-xray-pa": "false"}, "XRAY_PA_CONFIRMATION_REQUIRED"),
        ({"content-type": "image/png"}, "UNSUPPORTED_MEDIA_TYPE"),
        ({"content-encoding": "gzip"}, "UNSUPPORTED_MEDIA_TYPE"),
        ({"content-length": "invalid"}, "INVALID_XRAY_UPLOAD_REQUEST"),
        (
            {"content-length": str(validation.MAX_SOURCE_BYTES + 1)},
            "XRAY_BODY_TOO_LARGE",
        ),
    ],
)
def test_transport_headers(values, code):
    headers = Headers(
        {"content-type": "application/octet-stream", "x-xray-pa": "true"} | values
    )
    with pytest.raises(HTTPException) as error:
        validation.upload_headers(headers)
    assert error.value.detail == code
