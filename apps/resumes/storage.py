"""Single place that translates between relative DB paths and the private root."""

import logging
from pathlib import Path

from django.conf import settings

logger = logging.getLogger(__name__)

RESUME_DIR = "resumes"


def storage_root() -> Path:
    try:
        root = Path(settings.PRIVATE_MEDIA_ROOT)
    except Exception:
        logger.exception("PRIVATE_MEDIA_ROOT is not configured or invalid")
        raise
    return root


def write_resume_file(storage_name: str, data: bytes) -> str:
    """Persist bytes under PRIVATE_MEDIA_ROOT/resumes/; return relative path."""
    relative_path = f"{RESUME_DIR}/{storage_name}"
    logger.info(
        "Writing resume file %r (%d bytes)",
        relative_path,
        len(data),
    )

    try:
        target_dir = storage_root() / RESUME_DIR
        target_dir.mkdir(parents=True, exist_ok=True)
        (target_dir / storage_name).write_bytes(data)
    except OSError as exc:
        # Disk full, permission denied, read-only FS, etc. Callers rely on
        # this raising so the surrounding request can be rolled back / 500'd.
        logger.error(
            "Failed to write resume file %r: %s",
            relative_path,
            exc,
        )
        raise
    except Exception:
        logger.exception("Unexpected error while writing resume file %r", relative_path)
        raise

    logger.info("Wrote resume file %r", relative_path)
    return relative_path


def delete_resume_file(relative_path: str) -> None:
    """Best-effort orphan cleanup; never raises."""
    try:
        (storage_root() / relative_path).unlink(missing_ok=True)
    except OSError as exc:
        # Contract says never raise, but we still want visibility: a failed
        # cleanup leaves an orphan on disk that operators may need to sweep.
        logger.warning("Could not delete resume file %r: %s", relative_path, exc)
    except Exception:
        logger.exception("Unexpected error while deleting resume file %r", relative_path)
    else:
        logger.info("Deleted resume file %r", relative_path)
