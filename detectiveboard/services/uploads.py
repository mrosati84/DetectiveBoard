"""Card image upload handling."""

import os
import shutil
import uuid
from pathlib import Path
from typing import cast

from flask import current_app
from werkzeug.datastructures import FileStorage

from detectiveboard.config import MAX_IMAGE_BYTES, UPLOAD_TOO_LARGE_MESSAGE

UPLOAD_URL_PREFIX = "/static/uploads/"
_JPEG_MAGIC = b"\xff\xd8\xff"
_PNG_MAGIC = b"\x89PNG\r\n\x1a\n"
_ALLOWED_EXTENSIONS = {
    "jpg": "jpg",
    "jpeg": "jpg",
    "png": "png",
}


def _detect_image_format(header: bytes) -> str | None:
    if header.startswith(_JPEG_MAGIC):
        return "jpg"
    if header.startswith(_PNG_MAGIC):
        return "png"
    return None


def save_uploaded_card_image(file: FileStorage | None) -> str | None:
    if not file or not file.filename:
        return None

    parts = file.filename.rsplit(".", 1)
    if len(parts) != 2:
        raise ValueError("Only jpg/png images are accepted")

    ext = parts[-1].lower()
    expected_format = _ALLOWED_EXTENSIONS.get(ext)
    if expected_format is None:
        raise ValueError("Only jpg/png images are accepted")

    _ = file.stream.seek(0, os.SEEK_END)
    file_size = file.stream.tell()
    _ = file.stream.seek(0)
    if file_size == 0:
        raise ValueError("Uploaded image file is empty")
    if file_size > MAX_IMAGE_BYTES:
        raise ValueError(UPLOAD_TOO_LARGE_MESSAGE)

    header = file.stream.read(8)
    _ = file.stream.seek(0)
    detected_format = _detect_image_format(header)
    if detected_format is None:
        raise ValueError(
            "Invalid image file. Only valid JPEG and PNG images are accepted."
        )
    if detected_format != expected_format:
        raise ValueError("Image file content does not match its file extension")

    filename = f"{uuid.uuid4().hex}.{detected_format}"
    upload_folder = cast("str", current_app.config["UPLOAD_FOLDER"])
    os.makedirs(upload_folder, exist_ok=True)
    file.save(os.path.join(upload_folder, filename))
    return f"{UPLOAD_URL_PREFIX}{filename}"


def _resolve_upload_file(
    image_path: str | None, upload_folder: str
) -> tuple[Path, Path, str] | None:
    """Validate and resolve an upload URL path inside ``upload_folder``.

    Returns ``(base_dir, target, filename)`` when safe, or ``None`` for
    empty/non-upload paths and path-traversal attempts (including escaping
    symlinks).
    """
    if not image_path or not image_path.startswith(UPLOAD_URL_PREFIX):
        return None

    filename = image_path[len(UPLOAD_URL_PREFIX) :]
    if not filename or "/" in filename or "\\" in filename or filename in (".", ".."):
        return None

    base_dir = Path(upload_folder).resolve()
    target = (base_dir / filename).resolve()
    try:
        _ = target.relative_to(base_dir)
    except ValueError:
        return None
    if target == base_dir:
        return None
    return base_dir, target, filename


def delete_upload_file(image_path: str | None, upload_folder: str) -> bool:
    """Safely delete an uploaded image file inside ``upload_folder``.

    Returns ``True`` when a file was deleted, ``False`` otherwise. Ignores
    ``None``, empty strings, non-upload paths, traversal attempts, and missing
    files.
    """
    resolved = _resolve_upload_file(image_path, upload_folder)
    if resolved is None:
        return False

    _, target, _ = resolved
    try:
        target.unlink()
    except FileNotFoundError:
        return False
    except OSError:
        return False
    return True


def duplicate_upload_file(image_path: str | None, upload_folder: str) -> str | None:
    """Safely duplicate an uploaded image file inside ``upload_folder``.

    Generates a new UUID filename preserving the normalized extension
    (``jpg`` or ``png``). Returns the new ``/static/uploads/<uuid>.<ext>``
    URL path, or ``None`` if the source path is invalid, unsupported, missing,
    or cannot be copied.
    """
    resolved = _resolve_upload_file(image_path, upload_folder)
    if resolved is None:
        return None

    base_dir, target, filename = resolved
    parts = filename.rsplit(".", 1)
    if len(parts) != 2:
        return None
    normalized_ext = _ALLOWED_EXTENSIONS.get(parts[-1].lower())
    if normalized_ext is None:
        return None
    if not target.is_file():
        return None

    new_filename = f"{uuid.uuid4().hex}.{normalized_ext}"
    dest = base_dir / new_filename
    try:
        _ = shutil.copyfile(target, dest)
    except OSError:
        try:
            dest.unlink(missing_ok=True)
        except OSError:
            pass
        return None
    return f"{UPLOAD_URL_PREFIX}{new_filename}"
