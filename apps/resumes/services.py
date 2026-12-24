"""Resume upload/versioning domain operations."""

import logging

from django.db import transaction
from django.utils import timezone

from apps.resumes import storage
from apps.resumes.parsers import extract_resume_text, ExtractionError
from apps.resumes.models import (
    ExtractionStatus,
    Resume,
    ResumeExtraction,
    ResumeVersion,
    ReviewStatus,
    ExtractionReview,
)
from shared.validators import (
    UploadValidationError,
    generate_storage_name,
    validate_resume_upload,
)

logger = logging.getLogger(__name__)


def _user_email(candidate_profile):
    """Best-effort user identifier for logging."""
    return getattr(getattr(candidate_profile, "user", None), "email", None)


@transaction.atomic
def upload_resume_version(candidate_profile, upload):
    """Validate, store privately, and append an immutable version.

    Creates the master resume on first upload. Never touches current_version:
    promotion happens only through the approval workflow.
    """
    user_email = _user_email(candidate_profile)
    filename = getattr(upload, "name", None)
    logger.info(
        "Resume upload started: user=%s filename=%r declared_size=%s",
        user_email,
        filename,
        getattr(upload, "size", None),
    )

    try:
        info = validate_resume_upload(upload)
    except UploadValidationError:
        logger.warning(
            "Resume upload rejected at validation: user=%s filename=%r",
            user_email,
            filename,
        )
        raise
    except Exception:
        logger.exception(
            "Unexpected error during resume validation: user=%s filename=%r",
            user_email,
            filename,
        )
        raise

    try:
        data = upload.read()
    except Exception:
        logger.exception(
            "Failed to read uploaded file stream: user=%s filename=%r",
            user_email,
            filename,
        )
        raise

    logger.info(
        "Resume upload validated: user=%s format=%s bytes=%d sha256=%s",
        user_email,
        info.format,
        info.size,
        info.sha256,
    )

    try:
        resume, created = Resume.objects.get_or_create(candidate_profile=candidate_profile)
    except Exception:
        logger.exception("Failed to get or create master Resume: user=%s", user_email)
        raise

    if created:
        logger.info("Created master resume: user=%s resume_pk=%s", user_email, resume.pk)

    try:
        storage_name = generate_storage_name(info.format)
    except Exception:
        logger.exception(
            "Failed to generate storage name: user=%s format=%s",
            user_email,
            info.format,
        )
        raise

    try:
        relative_path = storage.write_resume_file(storage_name, data)
    except OSError:
        logger.exception(
            "Failed to write resume file to storage: user=%s storage_name=%r",
            user_email,
            storage_name,
        )
        raise
    except Exception:
        logger.exception(
            "Unexpected error writing resume file: user=%s storage_name=%r",
            user_email,
            storage_name,
        )
        raise

    logger.info(
        "Resume file stored: user=%s path=%r bytes=%d",
        user_email,
        relative_path,
        len(data),
    )

    try:
        last = (
            ResumeVersion.objects.select_for_update()
            .filter(resume=resume)
            .order_by("-version_number")
            .first()
        )
        version = ResumeVersion.objects.create(
            resume=resume,
            version_number=(last.version_number + 1) if last else 1,
            file_path=relative_path,
            original_filename=(filename or "")[:255] or None,
            file_format=info.format,
            file_size=info.size,
            file_hash=info.sha256,
        )
    except Exception:
        logger.exception(
            "Failed to create ResumeVersion row; deleting stored file: user=%s path=%r",
            user_email,
            relative_path,
        )
        storage.delete_resume_file(relative_path)
        raise

    logger.info(
        "Resume version created: user=%s version_pk=%s version_number=%s format=%s bytes=%d",
        user_email,
        version.pk,
        version.version_number,
        info.format,
        info.size,
    )
    return resume, version


@transaction.atomic
def run_extraction(resume_version):
    """Create a new extraction attempt and run the parser synchronously.

    Failures are persisted as failed attempts with a client-safe message;
    unexpected errors are logged server-side and never leaked to clients.
    """
    version_pk = getattr(resume_version, "pk", None)
    logger.info(
        "Resume extraction started: version_pk=%s format=%r",
        version_pk,
        getattr(resume_version, "file_format", None),
    )

    try:
        last = (
            ResumeExtraction.objects.select_for_update()
            .filter(resume_version=resume_version)
            .order_by("-attempt_number")
            .first()
        )
        attempt = ResumeExtraction.objects.create(
            resume_version=resume_version,
            attempt_number=(last.attempt_number + 1) if last else 1,
            status=ExtractionStatus.PENDING,
            started_at=timezone.now(),
        )
    except Exception:
        logger.exception("Failed to create extraction attempt: version_pk=%s", version_pk)
        raise

    logger.info(
        "Extraction attempt created: version_pk=%s attempt_pk=%s attempt_number=%s",
        version_pk,
        attempt.pk,
        attempt.attempt_number,
    )

    try:
        attempt.status = ExtractionStatus.PROCESSING
        attempt.save(update_fields=["status"])
    except Exception:
        logger.exception(
            "Failed to mark extraction attempt PROCESSING: attempt_pk=%s",
            attempt.pk,
        )
        raise

    def _fail(message):
        """Persist a FAILED state with a client-safe message."""
        attempt.status = ExtractionStatus.FAILED
        attempt.error_message = message
        attempt.completed_at = timezone.now()
        attempt.save(update_fields=["status", "error_message", "completed_at"])
        return attempt

    try:
        data = (storage.storage_root() / resume_version.file_path).read_bytes()
        result = extract_resume_text(resume_version.file_format, data)
    except FileNotFoundError:
        logger.warning(
            "Stored resume file missing: attempt_pk=%s version_pk=%s path=%r",
            attempt.pk,
            version_pk,
            resume_version.file_path,
        )
        return _fail("Stored file is missing; please re-upload the resume.")
    except ExtractionError as exc:
        logger.warning(
            "Extraction rejected: attempt_pk=%s version_pk=%s reason=%s",
            attempt.pk,
            version_pk,
            exc,
        )
        return _fail(str(exc))
    except Exception:
        logger.exception(
            "Unexpected extraction error: attempt_pk=%s version_pk=%s",
            attempt.pk,
            version_pk,
        )
        return _fail("Unexpected extraction error.")

    try:
        attempt.status = ExtractionStatus.COMPLETED
        attempt.extracted_data = {
            "text": result.text,
            "page_count": result.page_count,
            "char_count": result.char_count,
        }
        attempt.parser_name = result.parser_name
        attempt.parser_version = result.parser_version
        attempt.completed_at = timezone.now()
        attempt.save(
            update_fields=[
                "status",
                "extracted_data",
                "parser_name",
                "parser_version",
                "completed_at",
            ]
        )
    except Exception:
        logger.exception(
            "Failed to persist successful extraction: attempt_pk=%s",
            attempt.pk,
        )
        raise

    logger.info(
        "Resume extraction completed: attempt_pk=%s pages=%d chars=%d parser=%s@%s",
        attempt.pk,
        result.page_count,
        result.char_count,
        result.parser_name,
        result.parser_version,
    )
    return attempt


@transaction.atomic
def get_or_create_review(extraction, user):
    """Initialize a review draft from a completed extraction."""
    extraction_pk = getattr(extraction, "pk", None)
    user_email = _user_email(user)

    logger.info(
        "Review draft requested: extraction_pk=%s user=%s",
        extraction_pk,
        user_email,
    )

    if extraction.status != ExtractionStatus.COMPLETED:
        # Expected rejection: caller asked to review a PENDING/PROCESSING/FAILED
        # extraction. Log the actual status so operators can see which state
        # tripped it (e.g. a retry against a FAILED attempt, or a race with
        # extraction finishing).
        logger.warning(
            "Review draft rejected: extraction_pk=%s status=%s user=%s",
            extraction_pk,
            getattr(extraction, "status", None),
            user_email,
        )
        raise ValueError("Only completed extractions can be reviewed.")

    try:
        review, created = ExtractionReview.objects.get_or_create(
            extraction=extraction,
            defaults={
                "reviewed_data": extraction.extracted_data,
                "reviewed_by": user,
            },
        )
    except Exception:
        logger.exception(
            "Failed to get or create review: extraction_pk=%s user=%s",
            extraction_pk,
            user_email,
        )
        raise

    if created:
        logger.info(
            "Review draft created: review_pk=%s extraction_pk=%s user=%s",
            review.pk,
            extraction_pk,
            user_email,
        )
    else:
        logger.info(
            "Existing review draft returned: review_pk=%s extraction_pk=%s status=%s user=%s",
            review.pk,
            extraction_pk,
            getattr(review, "status", None),
            user_email,
        )

    return review


@transaction.atomic
def update_review_draft(review, new_data, user):
    """Update the candidate's editable draft; moves status to in_review."""
    review_pk = getattr(review, "pk", None)
    user_email = _user_email(user)
    previous_status = getattr(review, "status", None)

    logger.info(
        "Review draft update requested: review_pk=%s status=%s user=%s",
        review_pk,
        previous_status,
        user_email,
    )

    if review.status in (ReviewStatus.APPROVED, ReviewStatus.REJECTED):
        # Expected rejection: the draft is finalized and immutable. Log the
        # terminal status so operators can distinguish "approved" vs
        # "rejected" when diagnosing client-side retry bugs.
        logger.warning(
            "Review draft update rejected: review_pk=%s finalized status=%s user=%s",
            review_pk,
            review.status,
            user_email,
        )
        raise ValueError("Cannot edit a finalized review.")

    review.reviewed_data = new_data
    review.status = ReviewStatus.IN_REVIEW
    review.reviewed_by = user
    review.reviewed_at = timezone.now()

    try:
        review.save(
            update_fields=[
                "reviewed_data",
                "status",
                "reviewed_by",
                "reviewed_at",
                "updated_at",
            ]
        )
    except Exception:
        logger.exception(
            "Failed to save review draft update: review_pk=%s user=%s",
            review_pk,
            user_email,
        )
        raise

    logger.info(
        "Review draft updated: review_pk=%s status=%s->%s user=%s",
        review_pk,
        previous_status,
        getattr(review, "status", None),
        user_email,
    )
    return review
