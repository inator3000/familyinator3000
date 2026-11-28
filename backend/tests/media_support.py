"""Test images and multipart uploads for the media routes (thinginator3000's
hostile-file set)."""

from __future__ import annotations

import json
from io import BytesIO
from uuid import uuid4

from PIL import Image

from tests.app_http import app_request_raw
from tests.family_support import Member


def image_bytes(
    color: str = "orange",
    size: tuple[int, int] = (64, 48),
    fmt: str = "PNG",
    *,
    exif_orientation: int | None = None,
) -> bytes:
    image = Image.new("RGB", size, color)
    out = BytesIO()
    if exif_orientation is not None:
        exif = Image.Exif()
        exif[0x0112] = exif_orientation
        exif[0x8825] = {2: (50.0, 27.0, 0.0)}  # GPS latitude, to prove it is stripped
        image.save(out, fmt, exif=exif)
    else:
        image.save(out, fmt)
    return out.getvalue()


def gps_jpeg(
    latitude=(50.0, 27.0, 0.0),
    latitude_ref="N",
    longitude=(30.0, 31.0, 24.6),
    longitude_ref="E",
    status: str | None = None,
    fmt: str = "JPEG",
) -> bytes:
    """A small generated image with an EXIF GPS block (refs left out when None)."""

    block: dict[int, object] = {2: latitude, 4: longitude}
    if latitude_ref is not None:
        block[1] = latitude_ref
    if longitude_ref is not None:
        block[3] = longitude_ref
    if status is not None:
        block[9] = status
    exif = Image.Exif()
    exif[0x8825] = block
    out = BytesIO()
    Image.new("RGB", (64, 48), "teal").save(out, fmt, exif=exif)
    return out.getvalue()


def multiscan_jpeg(width: int, height: int) -> bytes:
    """A valid baseline (SOF0) grey JPEG with one scan per component, which
    Pillow cannot write: three components at 1x1 sampling, all-ones
    quantisation, one-symbol Huffman tables. Every 8x8 block of value 128 is
    DC difference 0 then end-of-block: the bits ``00``."""

    def segment(marker: int, payload: bytes) -> bytes:
        return bytes([0xFF, marker]) + (len(payload) + 2).to_bytes(2, "big") + payload

    one_symbol = bytes([1] + [0] * 15) + b"\x00"
    frame = bytes([8]) + height.to_bytes(2, "big") + width.to_bytes(2, "big") + bytes([3])
    frame += b"".join(bytes([component, 0x11, 0]) for component in (1, 2, 3))
    blocks = ((width + 7) // 8) * ((height + 7) // 8)
    bits = 2 * blocks
    scan_data = b"\x00" * (bits // 8) + (bytes([0xFF >> (bits % 8)]) if bits % 8 else b"")
    scans = b"".join(
        segment(0xDA, bytes([1, component, 0x00, 0, 63, 0])) + scan_data for component in (1, 2, 3)
    )
    return (
        b"\xff\xd8"
        + segment(0xDB, b"\x00" + bytes([1] * 64))
        + segment(0xC0, frame)
        + segment(0xC4, b"\x00" + one_symbol)
        + segment(0xC4, b"\x10" + one_symbol)
        + scans
        + b"\xff\xd9"
    )


def lossless_jpeg(width: int, height: int) -> bytes:
    """A grey lossless (SOF3) JPEG: one component, predictor 1, every sample
    128 coded as difference 0 with a one-symbol table (one bit each)."""

    def segment(marker: int, payload: bytes) -> bytes:
        return bytes([0xFF, marker]) + (len(payload) + 2).to_bytes(2, "big") + payload

    frame = bytes([8]) + height.to_bytes(2, "big") + width.to_bytes(2, "big") + b"\x01\x01\x11\x00"
    bits = width * height
    scan_data = b"\x00" * (bits // 8) + (bytes([0xFF >> (bits % 8)]) if bits % 8 else b"")
    return (
        b"\xff\xd8"
        + segment(0xC3, frame)
        + segment(0xC4, b"\x00" + bytes([1] + [0] * 15) + b"\x00")
        + segment(0xDA, bytes([1, 1, 0x00, 1, 0, 0]))
        + scan_data
        + b"\xff\xd9"
    )


def mpo_bytes() -> bytes:
    """A JPEG carrying a second (preview) frame in an MP index, as cameras write."""

    out = BytesIO()
    Image.new("RGB", (1200, 900), "navy").save(
        out, "MPO", save_all=True, append_images=[Image.new("RGB", (640, 480), "gold")]
    )
    return out.getvalue()


PDF = b"%PDF-1.4\n1 0 obj << /Type /Catalog >> endobj\ntrailer << /Root 1 0 R >>\n%%EOF\n"


TEXT = "Перепис 1897: Коваленко Микола\n".encode()


def multipart(
    files: list[tuple[bytes, str]],
    fields: dict[str, str] | None = None,
    content_type: str = "application/octet-stream",
) -> tuple[bytes, str]:
    boundary = f"family-{uuid4().hex}"
    parts = []
    for name, value in (fields or {}).items():
        parts.append(
            f'--{boundary}\r\nContent-Disposition: form-data; name="{name}"\r\n\r\n{value}\r\n'.encode()
        )
    for data, file_name in files:
        parts.append(
            (
                f"--{boundary}\r\n"
                f'Content-Disposition: form-data; name="file"; filename="{file_name}"\r\n'
                f"Content-Type: {content_type}\r\n\r\n"
            ).encode()
            + data
            + b"\r\n"
        )
    parts.append(f"--{boundary}--\r\n".encode())
    return b"".join(parts), f"multipart/form-data; boundary={boundary}"


async def upload_many(member: Member, files: list[tuple[bytes, str]], **fields: str):
    """POST files to /api/media; the status and the JSON answer."""

    body, multipart_type = multipart(files, {k: v for k, v in fields.items() if v is not None})
    status, _headers, response = await app_request_raw(
        "POST",
        "/api/media",
        body=body,
        content_type=multipart_type,
        headers={
            "authorization": f"Bearer {member.token}",
            **({"x-workspace-id": member.workspace} if member.workspace is not None else {}),
        },
        client_host=member.host,
    )
    return status, (json.loads(response) if response else {})


async def upload(member: Member, data: bytes, file_name: str = "file.bin", **fields: str):
    """One file; on success the answer is the one media item."""

    status, body = await upload_many(member, [(data, file_name)], **fields)
    if status == 201:
        return status, body["items"][0]
    return status, body


async def download(member: Member, path: str) -> tuple[int, dict[str, str], bytes]:
    status, headers, body = await app_request_raw(
        "GET", path, headers={"authorization": f"Bearer {member.token}"}, client_host=member.host
    )
    return status, {name.lower(): value for name, value in headers}, body


def decoded(data: bytes) -> Image.Image:
    image = Image.open(BytesIO(data))
    image.load()
    return image
