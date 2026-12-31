"""Validate an entire upload batch locally before contacting Gemini."""

from io import BytesIO

from PIL import Image

MIME_TYPES = {"JPEG": "image/jpeg", "PNG": "image/png", "WEBP": "image/webp"}
MAX_BYTES = 12 * 1024 * 1024
MAX_PIXELS = 24_000_000


class ReceiptError(Exception):
    """Safe upload guidance without filenames or decoder details."""


def validate_receipts(images: list[bytes]) -> list[tuple[str, bytes]]:
    if sum(map(len, images)) > MAX_BYTES:
        raise ReceiptError("Upload smaller photos or split the batch. The limit is 12 MiB.")
    checked = []
    for index, data in enumerate(images, start=1):
        try:
            with Image.open(BytesIO(data), formats=list(MIME_TYPES)) as image:
                mime = MIME_TYPES[image.format]
                if image.width * image.height > MAX_PIXELS:
                    raise ReceiptError(f"Resize photo {index} to at most 24 megapixels.")
                if getattr(image, "is_animated", False):
                    raise ReceiptError(f"Replace photo {index} with a still image.")
                image.verify()
            # verify() checks the file structure. Reopen to decode the pixels too.
            with Image.open(BytesIO(data), formats=list(MIME_TYPES)) as image:
                image.load()
        except (OSError, ValueError, SyntaxError, Image.DecompressionBombError, EOFError):
            raise ReceiptError(
                f"Cannot read photo {index}. Replace it with a clear JPEG, PNG or WebP."
            ) from None
        checked.append((mime, data))
    return checked
