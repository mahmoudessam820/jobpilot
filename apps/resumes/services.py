"""Resume upload/versioning domain operations."""

from django.db import transaction

from apps.resumes import storage
from apps.resumes.models import Resume, ResumeVersion
from shared.validators import generate_storage_name, validate_resume_upload


@transaction.atomic
def upload_resume_version(candidate_profile, upload):
    """Validate, store privately, and append an immutable version.

    Creates the master resume on first upload. Never touches current_version:
    promotion happens only through the approval workflow.
    """
    info = validate_resume_upload(upload)
    data = upload.read()
    resume, _created = Resume.objects.get_or_create(candidate_profile=candidate_profile)
    storage_name = generate_storage_name(info.format)
    relative_path = storage.write_resume_file(storage_name, data)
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
            original_filename=(upload.name or "")[:255] or None,
            file_format=info.format,
            file_size=info.size,
            file_hash=info.sha256,
        )
    except Exception:
        storage.delete_resume_file(relative_path)
        raise
    return resume, version
