"""Image helpers: shrink/compress for the AI, colour the dNBR map, base64 for the API."""
from __future__ import annotations

import base64
import io

import numpy as np
from PIL import Image

# Long side in pixels. With detail="low", gpt-4o-mini bills a flat 2,833 tokens per image
# regardless of size (OpenAI vision guide), and works internally at about 512 px, so bigger is wasted.
AI_MAX_SIDE = 512
JPEG_QUALITY = 80

# USGS (Key & Benson) dNBR severity classes: (label, lower bound, upper bound, RGB colour)
SEVERITY_CLASSES = [
    ("Enhanced regrowth, high", -np.inf, -0.25, (122, 135, 55)),
    ("Enhanced regrowth, low", -0.25, -0.10, (172, 190, 77)),
    ("Unburned", -0.10, 0.10, (10, 224, 66)),
    ("Low severity", 0.10, 0.27, (255, 248, 20)),
    ("Moderate-low severity", 0.27, 0.44, (255, 175, 56)),
    ("Moderate-high severity", 0.44, 0.66, (255, 100, 27)),
    ("High severity", 0.66, np.inf, (164, 31, 214)),
]
MASKED_RGB = (60, 60, 60)  # cloud / water / no data


def to_jpeg(img: Image.Image, max_side: int = AI_MAX_SIDE, quality: int = JPEG_QUALITY) -> bytes:
    """Resize so the longer side is <= max_side and encode as JPEG (small, cheap to send)."""
    img = img.convert("RGB")
    img.thumbnail((max_side, max_side), Image.Resampling.LANCZOS)
    buf = io.BytesIO()
    img.save(buf, format="JPEG", quality=quality, optimize=True)
    return buf.getvalue()


def bytes_to_image(data: bytes) -> Image.Image:
    return Image.open(io.BytesIO(data))


def is_mostly_blank(img: Image.Image, threshold: float = 0.6) -> bool:
    """True if most pixels are black/transparent (e.g. a GIBS swath gap or no data)."""
    rgba = np.asarray(img.convert("RGBA"))
    blank = (rgba[..., 3] == 0) | (rgba[..., :3].max(axis=-1) < 8)
    return blank.mean() > threshold


def bright_fraction(img: Image.Image, level: int = 150) -> float:
    """Share of pixels bright in ALL channels - a crude cloud proxy (clouds are white/cyan in
    both true colour and the M11-I2-I1 false colour, while land is darker in at least one band)."""
    rgb = np.asarray(img.convert("RGB"))
    return float((rgb.min(axis=-1) > level).mean())


def colorize_dnbr(dnbr: np.ndarray) -> Image.Image:
    """Turn a dNBR array into an RGB image using the USGS severity colours."""
    rgb = np.zeros((*dnbr.shape, 3), dtype=np.uint8)
    rgb[:] = MASKED_RGB
    finite = np.isfinite(dnbr)
    for _label, lo, hi, colour in SEVERITY_CLASSES:
        rgb[finite & (dnbr >= lo) & (dnbr < hi)] = colour
    return Image.fromarray(rgb, mode="RGB")


def to_data_url(jpeg: bytes) -> str:
    """Base64 data URL, the format the OpenAI API accepts for inline images."""
    return "data:image/jpeg;base64," + base64.b64encode(jpeg).decode("ascii")
