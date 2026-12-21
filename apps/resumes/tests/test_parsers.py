import io

import pytest
from django.test import override_settings
from pypdf import PdfWriter

from apps.resumes.parsers import ExtractionError, extract_resume_text


def make_pdf(text: str) -> bytes:
    """Minimal single-page PDF with an uncompressed text content stream."""
    escaped = text.replace("\\", r"\\").replace("(", r"\(").replace(")", r"\)")
    content = f"BT /F1 12 Tf 72 720 Td ({escaped}) Tj ET".encode("latin-1")
    objects = [
        b"<< /Type /Catalog /Pages 2 0 R >>",
        b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
        b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] "
        b"/Resources << /Font << /F1 4 0 R >> >> /Contents 5 0 R >>",
        b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>",
        b"<< /Length " + str(len(content)).encode() + b" >>\nstream\n" + content + b"\nendstream",
    ]
    out = bytearray(b"%PDF-1.4\n")
    offsets = []
    for number, obj in enumerate(objects, start=1):
        offsets.append(len(out))
        out += f"{number} 0 obj\n".encode() + obj + b"\nendobj\n"
    xref_pos = len(out)
    out += f"xref\n0 {len(objects) + 1}\n".encode()
    out += b"0000000000 65535 f \n"
    for offset in offsets:
        out += f"{offset:010d} 00000 n \n".encode()
    out += (
        f"trailer\n<< /Size {len(objects) + 1} /Root 1 0 R >>\nstartxref\n{xref_pos}\n%%EOF"
    ).encode()
    return bytes(out)


def make_docx(paragraphs) -> bytes:
    import docx

    document = docx.Document()
    for paragraph in paragraphs:
        document.add_paragraph(paragraph)
    buffer = io.BytesIO()
    document.save(buffer)
    return buffer.getvalue()


def test_pdf_text_extracted():
    result = extract_resume_text("pdf", make_pdf("Ada Lovelace - Engineer"))
    assert "Ada Lovelace" in result.text
    assert result.page_count == 1
    assert result.parser_name == "pypdf"


def test_docx_text_extracted():
    result = extract_resume_text("docx", make_docx(["Grace Hopper", "Compiler pioneer"]))
    assert "Grace Hopper" in result.text
    assert "Compiler pioneer" in result.text
    assert result.parser_name == "python-docx"


def test_encrypted_pdf_rejected():
    writer = PdfWriter()
    writer.add_blank_page(width=612, height=792)
    writer.encrypt("secret")
    buffer = io.BytesIO()
    writer.write(buffer)
    with pytest.raises(ExtractionError):
        extract_resume_text("pdf", buffer.getvalue())


def test_scanned_like_pdf_without_text_rejected():
    writer = PdfWriter()
    writer.add_blank_page(width=612, height=792)
    buffer = io.BytesIO()
    writer.write(buffer)
    with pytest.raises(ExtractionError):
        extract_resume_text("pdf", buffer.getvalue())


def test_empty_docx_rejected():
    with pytest.raises(ExtractionError):
        extract_resume_text("docx", make_docx([]))


def test_corrupt_pdf_rejected():
    with pytest.raises(ExtractionError):
        extract_resume_text("pdf", b"%PDF-1.4\n garbage garbage")


@override_settings(RESUME_MAX_EXTRACTED_CHARS=10)
def test_oversized_text_rejected():
    with pytest.raises(ExtractionError):
        extract_resume_text("pdf", make_pdf("A very long resume text line"))


def test_unsupported_format_rejected():
    with pytest.raises(ExtractionError):
        extract_resume_text("txt", b"hello")
