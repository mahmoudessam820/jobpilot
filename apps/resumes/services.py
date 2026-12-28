"""Resume upload/versioning domain operations."""

import logging

from django.db import transaction
from django.utils import timezone

from apps.resumes import storage
from apps.resumes.parsers import extract_resume_text, ExtractionError
from apps.candidates.serializers import ApprovalDraftSerializer
from apps.candidates.services import apply_approved_data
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


# ---------------------------------------------------------------------------
# Upload resume version
# ---------------------------------------------------------------------------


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


# ---------------------------------------------------------------------------
# Run extraction
# ---------------------------------------------------------------------------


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


# ---------------------------------------------------------------------------
# Get or create review
# ---------------------------------------------------------------------------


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


# ---------------------------------------------------------------------------
# Update review draft
# ---------------------------------------------------------------------------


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


# ---------------------------------------------------------------------------
# Approve review
# ---------------------------------------------------------------------------


class DraftValidationError(ValueError):
    """Raised when reviewed_data fails the approval contract; carries details."""

    def __init__(self, errors):
        super().__init__("Reviewed draft failed validation.")
        self.errors = errors


@transaction.atomic
def approve_review(review, user):
    """Approve a review: apply the draft and promote the version atomically."""
    review_pk = getattr(review, "pk", None)
    user_email = getattr(user, "email", None)
    previous_status = getattr(review, "status", None)

    logger.info(
        "Review approval requested: review_pk=%s status=%s user=%s",
        review_pk,
        previous_status,
        user_email,
    )

    if review.status not in (ReviewStatus.PENDING, ReviewStatus.IN_REVIEW):
        # Expected rejection: the review is already in a terminal state.
        # Log the actual status so an operator can tell APPROVED vs. REJECTED
        # (a common symptom of a stale client or double-submit).
        logger.warning(
            "Review approval rejected: review_pk=%s already finalized status=%s user=%s",
            review_pk,
            review.status,
            user_email,
        )
        raise ValueError("Review is already finalized.")

    # Resolve the extraction once and reuse it; also surface a broken FK as
    # a logged failure rather than an uncaught ORM error.
    try:
        extraction = review.extraction
        extraction_status = extraction.status
    except Exception:
        logger.exception(
            "Failed to load extraction for review: review_pk=%s user=%s",
            review_pk,
            user_email,
        )
        raise

    if extraction_status != ExtractionStatus.COMPLETED:
        logger.warning(
            "Review approval rejected: review_pk=%s extraction status=%s not COMPLETED user=%s",
            review_pk,
            extraction_status,
            user_email,
        )
        raise ValueError("Only completed extractions can be approved.")

    try:
        draft_serializer = ApprovalDraftSerializer(data=review.reviewed_data or {})
        is_valid = draft_serializer.is_valid()
    except Exception:
        # A broken custom validator or unexpected serializer bug: log with
        # traceback before propagating so callers still get their error.
        logger.exception(
            "Unexpected error while validating approval draft: review_pk=%s user=%s",
            review_pk,
            user_email,
        )
        raise

    if not is_valid:
        # Log field-level errors — these are diagnostic (field names,
        # validation codes), not the reviewed_data itself (candidate PII).
        # If any custom validator echoes user content in its message, that
        # validator should be audited separately.
        logger.warning(
            "Review approval rejected: review_pk=%s draft validation failed errors=%s user=%s",
            review_pk,
            draft_serializer.errors,
            user_email,
        )
        raise DraftValidationError(draft_serializer.errors)

    try:
        version = extraction.resume_version
    except Exception:
        logger.exception(
            "Failed to resolve resume version for review: review_pk=%s user=%s",
            review_pk,
            user_email,
        )
        raise

    try:
        apply_approved_data(version.resume.candidate_profile, draft_serializer.validated_data)
    except Exception:
        # apply_approved_data may touch multiple related models; the enclosing
        # @transaction.atomic guarantees full rollback on failure.
        logger.exception(
            "Failed to apply approved draft data: review_pk=%s version_pk=%s user=%s",
            review_pk,
            getattr(version, "pk", None),
            user_email,
        )
        raise

    review.status = ReviewStatus.APPROVED
    review.approved_at = timezone.now()
    review.reviewed_by = user

    try:
        review.save(update_fields=["status", "approved_at", "reviewed_by", "updated_at"])
    except Exception:
        logger.exception(
            "Failed to persist review approval: review_pk=%s user=%s",
            review_pk,
            user_email,
        )
        raise

    try:
        resume = version.resume
    except Exception:
        logger.exception(
            "Failed to load master resume for promotion: review_pk=%s version_pk=%s user=%s",
            review_pk,
            getattr(version, "pk", None),
            user_email,
        )
        raise

    try:
        resume.current_version = version
        resume.save(update_fields=["current_version", "updated_at"])
    except Exception:
        logger.exception(
            "Failed to promote version to current: review_pk=%s version_pk=%s resume_pk=%s user=%s",
            review_pk,
            getattr(version, "pk", None),
            getattr(resume, "pk", None),
            user_email,
        )
        raise

    logger.info(
        "Review approved: review_pk=%s version_pk=%s resume_pk=%s status=%s->%s user=%s",
        review_pk,
        getattr(version, "pk", None),
        getattr(resume, "pk", None),
        previous_status,
        review.status,
        user_email,
    )
    return review


# ---------------------------------------------------------------------------
# Reject review
# ---------------------------------------------------------------------------


@transaction.atomic
def reject_review(review, user):
    """Reject a review: applies nothing and never promotes a version."""
    review_pk = getattr(review, "pk", None)
    user_email = getattr(user, "email", None)
    previous_status = getattr(review, "status", None)

    logger.info(
        "Review rejection requested: review_pk=%s status=%s user=%s",
        review_pk,
        previous_status,
        user_email,
    )

    if review.status not in (ReviewStatus.PENDING, ReviewStatus.IN_REVIEW):
        # Expected rejection: the review is already in a terminal state.
        # Log the actual status so an operator can tell APPROVED vs. REJECTED
        # — a stale client or double-submit is the usual cause.
        logger.warning(
            "Review rejection rejected: review_pk=%s already finalized status=%s user=%s",
            review_pk,
            review.status,
            user_email,
        )
        raise ValueError("Review is already finalized.")

    review.status = ReviewStatus.REJECTED
    review.reviewed_at = timezone.now()
    review.reviewed_by = user

    try:
        review.save(update_fields=["status", "reviewed_at", "reviewed_by", "updated_at"])
    except Exception:
        # The enclosing @transaction.atomic rolls back on re-raise; log with a
        # traceback so the failure is diagnosable even though the caller only
        # sees the propagated exception.
        logger.exception(
            "Failed to persist review rejection: review_pk=%s user=%s",
            review_pk,
            user_email,
        )
        raise

    logger.info(
        "Review rejected: review_pk=%s status=%s->%s user=%s",
        review_pk,
        previous_status,
        review.status,
        user_email,
    )
    return review
