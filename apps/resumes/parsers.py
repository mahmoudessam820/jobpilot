import io
import logging
from dataclasses import dataclass, field

import docx
import pypdf

from django.conf import settings


logger = logging.getLogger(__name__)


class ExtractionError(ValueError):
    """Raised when a file cannot be extracted; message is client-safe."""


@dataclass(frozen=True)
class ExtractionResult:
    text: str
    page_count: int
    char_count: int
    parser_name: str
    parser_version: str
    warnings: tuple[str, ...] = field(default_factory=tuple)


def extract_pdf(data: bytes) -> ExtractionResult:
    logger.info("Extracting text from PDF (%d bytes)", len(data))

    try:
        reader = pypdf.PdfReader(io.BytesIO(data))
    except pypdf.errors.PdfReadError as exc:
        # Expected for malformed / non-PDF inputs: log at WARNING with the
        # underlying reason, but surface the client-safe message.
        logger.warning("Rejected PDF: PdfReadError: %s", exc)
        raise ExtractionError("File is not a readable PDF document.") from exc
    except Exception:
        # Anything else from pypdf is a bug or unsupported construct;
        # record the traceback and still return a client-safe error.
        logger.exception("Unexpected error opening PDF for extraction")
        raise ExtractionError("File could not be extracted.") from None

    try:
        is_encrypted = reader.is_encrypted
        page_count = len(reader.pages)
    except Exception:
        logger.exception("Failed to inspect PDF structure (page count/encryption)")
        raise ExtractionError("File could not be extracted.")

    if is_encrypted:
        logger.warning("Rejected PDF: encrypted document")
        raise ExtractionError("Encrypted PDFs are not supported.")

    if page_count > settings.RESUME_MAX_PAGES:
        logger.warning(
            "Rejected PDF: page count %d exceeds limit %d",
            page_count,
            settings.RESUME_MAX_PAGES,
        )
        raise ExtractionError("Document exceeds the maximum supported page count.")

    # Per-page extraction: a single corrupt page should not poison the whole
    # document. Failures are logged and counted; the "no extractable text"
    # error path is refined below when failures were observed.
    text_parts: list[str] = []
    failed_pages = 0
    for index, page in enumerate(reader.pages):
        try:
            extracted = page.extract_text() or ""
        except Exception:
            failed_pages += 1
            logger.warning(
                "Failed to extract text from PDF page %d/%d",
                index + 1,
                page_count,
                exc_info=True,
            )
            continue
        if extracted:
            text_parts.append(extracted)

    text = "\n".join(text_parts).strip()

    if not text:
        if failed_pages:
            logger.warning(
                "Rejected PDF: no extractable text (%d of %d pages failed)",
                failed_pages,
                page_count,
            )
            raise ExtractionError(
                "No extractable text found (all pages failed or document is image-only)."
            )
        logger.warning("Rejected PDF: no extractable text (likely scanned/image-only)")
        raise ExtractionError(
            "No extractable text found (scanned/image PDF). OCR is not supported yet."
        )

    if len(text) > settings.RESUME_MAX_EXTRACTED_CHARS:
        logger.warning(
            "Rejected PDF: extracted text length %d exceeds limit %d",
            len(text),
            settings.RESUME_MAX_EXTRACTED_CHARS,
        )
        raise ExtractionError("Extracted text exceeds the maximum supported size.")

    result = ExtractionResult(
        text=text,
        page_count=page_count,
        char_count=len(text),
        parser_name="pypdf",
        parser_version=getattr(pypdf, "__version__", "unknown"),
    )
    logger.info(
        "Extracted PDF: pages=%d chars=%d failed_pages=%d parser=%s@%s",
        result.page_count,
        result.char_count,
        failed_pages,
        result.parser_name,
        result.parser_version,
    )
    return result


def extract_docx(data: bytes) -> ExtractionResult:
    logger.info("Extracting text from DOCX (%d bytes)", len(data))

    try:
        document = docx.Document(io.BytesIO(data))
    except Exception as exc:
        # python-docx raises a variety of errors for malformed archives
        # (BadZipFile, KeyError, ValueError, ...). Log with traceback, but
        # keep the client-facing message generic and safe.
        logger.warning(
            "Rejected DOCX: could not be opened: %s: %s",
            type(exc).__name__,
            exc,
            exc_info=True,
        )
        raise ExtractionError("File is not a readable DOCX document.") from exc

    chunks: list[str] = []
    try:
        chunks.extend(paragraph.text for paragraph in document.paragraphs if paragraph.text.strip())
        for table in document.tables:
            for row in table.rows:
                cells = [cell.text.strip() for cell in row.cells if cell.text.strip()]
                if cells:
                    chunks.append(" | ".join(cells))
    except Exception:
        # A structurally valid but unusual document.xml could still trip the
        # iterators. We already have a readable document, so log and proceed
        # with whatever text was collected so far.
        logger.exception("Unexpected error while iterating DOCX content; using partial text")

    text = "\n".join(chunks).strip()

    if not text:
        logger.warning("Rejected DOCX: no extractable text")
        raise ExtractionError("DOCX document contains no extractable text.")

    if len(text) > settings.RESUME_MAX_EXTRACTED_CHARS:
        logger.warning(
            "Rejected DOCX: extracted text length %d exceeds limit %d",
            len(text),
            settings.RESUME_MAX_EXTRACTED_CHARS,
        )
        raise ExtractionError("Extracted text exceeds the maximum supported size.")

    result = ExtractionResult(
        text=text,
        page_count=1,  # DOCX has no fixed pagination
        char_count=len(text),
        parser_name="python-docx",
        parser_version=getattr(docx, "__version__", "unknown"),
    )
    logger.info(
        "Extracted DOCX: chars=%d parser=%s@%s",
        result.char_count,
        result.parser_name,
        result.parser_version,
    )
    return result


PARSERS = {"pdf": extract_pdf, "docx": extract_docx}


def extract_resume_text(file_format: str, data: bytes) -> ExtractionResult:
    """Extract text for a stored resume version's format."""
    logger.info(
        "Text extraction requested: format=%r size=%d bytes",
        file_format,
        len(data),
    )

    parser = PARSERS.get(file_format)
    if parser is None:
        logger.warning("Text extraction rejected: unsupported format %r", file_format)
        raise ExtractionError(f"Unsupported format for extraction: {file_format}")

    try:
        result = parser(data)
    except ExtractionError:
        # The parser already logged the specific rejection reason.
        raise
    except Exception:
        # Defense in depth: a parser that raises something other than
        # ExtractionError would bypass the caller's expected error handling.
        # Convert it after recording the traceback.
        logger.exception("Unexpected error during %s text extraction", file_format)
        raise ExtractionError("File could not be extracted.") from None

    logger.info(
        "Text extraction succeeded: format=%s pages=%d chars=%d parser=%s@%s",
        file_format,
        result.page_count,
        result.char_count,
        result.parser_name,
        result.parser_version,
    )
    return result
