"""Visuels des formats : contrôle du fichier reçu, normalisation et enregistrement.

Tout fichier accepté est ré-encodé en WEBP : un fichier déguisé en image est refusé, les
métadonnées (position GPS...) disparaissent et le poids reste raisonnable. D'un GIF animé,
seule la première image est conservée.
"""

import hashlib
import io

from PIL import Image, ImageOps

from core.errors import AppError

from .models import Format, FormatImage

MAX_UPLOAD_BYTES = 5 * 1024 * 1024
MAX_PIXELS = 40_000_000
MAX_SIDE = 1600
ACCEPTED_FORMATS = ("JPEG", "PNG", "WEBP", "GIF", "BMP")


def _invalid(message: str) -> AppError:
    return AppError(400, "INVALID_IMAGE", message)


def prepare_image(upload) -> bytes:
    """Fichier envoyé -> octets WEBP prêts à être enregistrés."""
    if upload is None or not hasattr(upload, "read"):
        raise _invalid("Aucune image reçue.")
    if upload.size > MAX_UPLOAD_BYTES:
        raise AppError(413, "IMAGE_TOO_LARGE", "Image trop volumineuse (maximum 5 Mo).")
    try:
        with Image.open(upload, formats=ACCEPTED_FORMATS) as source:
            if source.width * source.height > MAX_PIXELS:
                raise _invalid("Image trop grande (maximum 40 mégapixels).")
            picture = ImageOps.exif_transpose(source)  # photos de téléphone : bonne orientation
            picture = picture.convert("RGBA" if picture.has_transparency_data else "RGB")
            picture.thumbnail((MAX_SIDE, MAX_SIDE))
            output = io.BytesIO()
            picture.save(output, "WEBP", quality=85)
    except OSError, ValueError, SyntaxError, Image.DecompressionBombError:
        raise _invalid(
            "Fichier illisible : envoyez une image JPG, PNG, WEBP, GIF ou BMP."
        ) from None
    return output.getvalue()


def save_image(fmt: Format, content: bytes) -> str:
    digest = hashlib.sha256(content).hexdigest()
    FormatImage.objects.update_or_create(
        format=fmt, defaults={"content": content, "digest": digest}
    )
    return digest


def image_path(format_id, digest: str | None) -> str | None:
    """Chemin (relatif à /api) du visuel ; ``None`` : le site affiche l'image par défaut."""
    return f"/public/formats/{format_id}/image?v={digest[:16]}" if digest else None
