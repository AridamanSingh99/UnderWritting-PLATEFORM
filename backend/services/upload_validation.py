"""Validation for uploaded application documents.

Uploads are untrusted input. This module:
  * reads each file with a hard size limit,
  * sanitises the filename (no path components, no unsafe characters),
  * allows only .pdf, .txt, and .json,
  * checks that the content matches the extension (signature or parse check),
  * ignores the client-declared Content-Type.
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass
from pathlib import Path

from fastapi import UploadFile

from backend.core.errors import PayloadTooLargeError, UnsupportedFileTypeError, ValidationFailed
from backend.schemas.common import DocumentRole

ALLOWED_EXTENSIONS: dict[str, str] = {
    ".pdf": "application/pdf",
    ".txt": "text/plain",
    ".json": "application/json",
}
_UNSAFE_CHARS = re.compile(r"[^A-Za-z0-9._-]+")
_MAX_STEM_LENGTH = 100
_CHUNK_BYTES = 64 * 1024


@dataclass(frozen=True)
class ValidatedFile:
    """A file that passed validation and is ready to store."""

    role: DocumentRole
    original_filename: str
    content_type: str
    data: bytes


def sanitize_filename(raw: str | None) -> str:
    """Return a safe display filename. Path components and unsafe characters are removed."""
    name = (raw or "").replace("\\", "/").rsplit("/", 1)[-1].strip()
    stem, dot, extension = name.rpartition(".")
    if not dot:
        stem, extension = name, ""
    safe_stem = _UNSAFE_CHARS.sub("_", stem).strip("._-")[:_MAX_STEM_LENGTH] or "document"
    safe_extension = _UNSAFE_CHARS.sub("", extension).lower()[:10]
    return f"{safe_stem}.{safe_extension}" if safe_extension else safe_stem


async def read_limited(upload: UploadFile, max_bytes: int) -> bytes:
    """Read an upload in chunks and stop as soon as it exceeds max_bytes."""
    chunks: list[bytes] = []
    total = 0
    while True:
        chunk = await upload.read(_CHUNK_BYTES)
        if not chunk:
            break
        total += len(chunk)
        if total > max_bytes:
            raise PayloadTooLargeError(
                f"File exceeds the {max_bytes} byte limit.",
                code="FILE_TOO_LARGE",
            )
        chunks.append(chunk)
    return b"".join(chunks)


def validate_upload(*, role: DocumentRole, raw_filename: str | None, data: bytes) -> ValidatedFile:
    """Validate one uploaded file and return its sanitised representation."""
    if not data:
        raise ValidationFailed("Uploaded file is empty.", code="EMPTY_FILE")
    filename = sanitize_filename(raw_filename)
    extension = Path(filename).suffix.lower()
    if extension not in ALLOWED_EXTENSIONS:
        accepted = ", ".join(sorted(ALLOWED_EXTENSIONS))
        raise UnsupportedFileTypeError(
            f"File type '{extension or 'none'}' is not allowed. Accepted types: {accepted}."
        )
    if not _content_matches(extension, data):
        raise ValidationFailed(
            f"File content does not match its '{extension}' extension.",
            code="INVALID_FILE_CONTENT",
        )
    return ValidatedFile(
        role=role,
        original_filename=filename,
        content_type=ALLOWED_EXTENSIONS[extension],
        data=data,
    )


def _content_matches(extension: str, data: bytes) -> bool:
    if extension == ".pdf":
        return data.startswith(b"%PDF-")
    if extension == ".txt":
        if b"\x00" in data:
            return False
        try:
            data.decode("utf-8")
        except UnicodeDecodeError:
            return False
        return True
    if extension == ".json":
        try:
            json.loads(data)
        except ValueError:
            return False
        return True
    return False