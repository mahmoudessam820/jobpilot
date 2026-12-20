import io
import zipfile

import pytest
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import override_settings

from shared.validators import (
    UploadValidationError,
    generate_storage_name,
    validate_resume_upload,
)


def pdf_bytes():
    return b"%PDF-1.4\n1 0 obj\n<<>>\nendobj\ntrailer\n<<>>\n%%EOF"


def docx_bytes():
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as archive:
        archive.writestr("word/document.xml", "<document/>")
        archive.writestr("[Content_Types].xml", "<Types/>")
    return buffer.getvalue()


def upload(name, data):
    return SimpleUploadedFile(name, data)


def test_valid_pdf_accepted():
    info = validate_resume_upload(upload("My CV.PDF", pdf_bytes()))
    assert info.format == "pdf"
    assert info.size == len(pdf_bytes())
    assert info.sha256


def test_valid_docx_accepted():
    info = validate_resume_upload(upload("cv.docx", docx_bytes()))
    assert info.format == "docx"


def test_unsupported_extension_rejected():
    with pytest.raises(UploadValidationError):
        validate_resume_upload(upload("cv.txt", pdf_bytes()))


def test_extension_content_mismatch_rejected():
    with pytest.raises(UploadValidationError):
        validate_resume_upload(upload("cv.pdf", docx_bytes()))
    with pytest.raises(UploadValidationError):
        validate_resume_upload(upload("cv.docx", pdf_bytes()))


def test_corrupt_docx_rejected():
    with pytest.raises(UploadValidationError):
        validate_resume_upload(upload("cv.docx", b"PK\x03\x04 not a real zip"))


def test_empty_file_rejected():
    with pytest.raises(UploadValidationError):
        validate_resume_upload(upload("cv.pdf", b""))


@override_settings(RESUME_UPLOAD_MAX_BYTES=32)
def test_oversized_rejected():
    with pytest.raises(UploadValidationError):
        validate_resume_upload(upload("cv.pdf", pdf_bytes() + b"\n" * 64))


def test_storage_names_random_and_extension_preserved():
    first = generate_storage_name("pdf")
    second = generate_storage_name("pdf")
    assert first != second
    assert first.endswith(".pdf")
    assert "My CV" not in first
