"""Kelgan rasmni xavfsiz o'qish: hajm chegarasi, EXIF orientatsiyasi, BGR massiv."""

import io

import numpy as np
from PIL import Image, ImageOps, UnidentifiedImageError

# Juda katta (decompression bomb) rasmlardan himoya: selfi uchun 40 MP yetarli.
Image.MAX_IMAGE_PIXELS = 40_000_000


class InvalidImageError(ValueError):
    pass


def decode_image(data: bytes) -> np.ndarray:
    """JPEG/PNG baytlarini OpenCV/insightface kutadigan BGR massivga aylantiradi.

    `cv2.imdecode` EXIF'ni hisobga olmaydi, Android rasmlari esa ko'pincha burilgan keladi —
    shuning uchun avval `exif_transpose` qo'llanadi.
    """
    try:
        with Image.open(io.BytesIO(data)) as image:
            image = ImageOps.exif_transpose(image)
            rgb = np.asarray(image.convert("RGB"))
    except (UnidentifiedImageError, OSError, Image.DecompressionBombError) as exc:
        raise InvalidImageError(str(exc)) from exc
    return np.ascontiguousarray(rgb[:, :, ::-1])
