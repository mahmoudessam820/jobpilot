import io
import uuid
import hashlib
import logging
import zipfile
from dataclasses import dataclass

from django.conf import settings

logger = logging.getLogger(__name__)

PDF_MAGIC = b"%PDF-"
ZIP_MAGIC = b"PK\x03\x04"
_CHUNK_SIZE = 1024 * 1024


class UploadValidationError(ValueError):
    """Raised when an uploaded file fails validation."""


@dataclass(frozen=True)
class UploadInfo:
    format: str
    size: int
    sha256: str


def generate_storage_name(fmt: str) -> str:
    """Random server-side name; never derived from user input."""
    try:
        name = f"{uuid.uuid4().hex}.{fmt}"
    except Exception:
        logger.exception("Failed to generate storage name for format=%r", fmt)
        raise
    logger.debug("Generated storage name %r for format=%r", name, fmt)
    return name


def _read_all(fileobj) -> bytes:
    chunks = []
    try:
        while chunk := fileobj.read(_CHUNK_SIZE):
            chunks.append(chunk)
    except OSError as exc:
        # A read failure means the upload cannot be validated; surface it as
        # a validation error so callers get a 400 rather than a 500.
        logger.warning("I/O error while reading uploaded file: %s", exc)
        raise UploadValidationError("Uploaded file could not be read.") from exc
    except Exception:
        logger.exception("Unexpected error while reading uploaded file")
        raise
    return b"".join(chunks)


def _detect_pdf(data: bytes) -> bool:
    return data.startswith(PDF_MAGIC)


def _detect_docx(data: bytes) -> bool:
    if not data.startswith(ZIP_MAGIC):
        return False
    try:
        with zipfile.ZipFile(io.BytesIO(data)) as archive:
            if archive.testzip() is not None:
                return False
            return "word/document.xml" in archive.namelist()
    except zipfile.BadZipFile:
        return False
    except Exception:
        # Corrupt / unsupported zip payloads: treat as "not a DOCX" instead
        # of crashing the validator. The caller will then reject the upload
        # with the more specific "content does not match" error.
        logger.warning(
            "Unexpected error while inspecting potential DOCX content",
            exc_info=True,
        )
        return False


def _extension_of(name: str) -> str:
    return name.rsplit(".", 1)[-1].strip().lower() if "." in name else ""


def validate_resume_upload(upload) -> UploadInfo:
    """Validate extension, detected type, size, and content; return metadata.

    Accepts a Django UploadedFile (or file-like object with name/size).
    Leaves the stream rewound so callers can persist it afterwards.
    """
    filename = getattr(upload, "name", "") or ""

    try:
        extension = _extension_of(filename)
        if extension not in ("pdf", "docx"):
            logger.warning(
                "Rejected upload %r: unsupported extension %r",
                filename,
                extension,
            )
            raise UploadValidationError("Unsupported file extension. Use PDF or DOCX.")

        max_bytes = settings.RESUME_UPLOAD_MAX_BYTES

        declared = getattr(upload, "size", None)

        if declared is not None and declared > max_bytes:
            logger.warning(
                "Rejected upload %r: declared size %d exceeds limit %d",
                filename,
                declared,
                max_bytes,
            )
            raise UploadValidationError("File exceeds the maximum allowed size.")

        data = _read_all(upload)

        if not data:
            logger.warning("Rejected upload %r: empty file", filename)
            raise UploadValidationError("Uploaded file is empty.")

        if len(data) > max_bytes:
            logger.warning(
                "Rejected upload %r: actual size %d exceeds limit %d",
                filename,
                len(data),
                max_bytes,
            )
            raise UploadValidationError("File exceeds the maximum allowed size.")

        if _detect_pdf(data):
            detected = "pdf"
        elif _detect_docx(data):
            detected = "docx"
        else:
            detected = None

        if detected is None:
            logger.warning(
                "Rejected upload %r: content does not match a supported document type",
                filename,
            )
            raise UploadValidationError("File content does not match a supported document type.")
        if detected != extension:
            logger.warning(
                "Rejected upload %r: detected content type %r != extension %r",
                filename,
                detected,
                extension,
            )
            raise UploadValidationError("File content does not match its extension.")

        try:
            upload.seek(0)
        except Exception:
            logger.exception("Failed to rewind upload stream for %r", filename)
            raise

        info = UploadInfo(
            format=detected,
            size=len(data),
            sha256=hashlib.sha256(data).hexdigest(),
        )
        logger.info(
            "Accepted resume upload %r: format=%s size=%d sha256=%s",
            filename,
            info.format,
            info.size,
            info.sha256,
        )
        return info

    except UploadValidationError:
        # Each rejection site already logged the specific reason at WARNING.
        raise
    except Exception:
        # Unexpected failure (missing setting, stream bug, etc.): log with
        # traceback and re-raise so the caller's error handling still fires.
        logger.exception("Unexpected error while validating resume upload %r", filename)
        raise
