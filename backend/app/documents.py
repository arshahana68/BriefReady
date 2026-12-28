import io
import os
import re
import zipfile
from typing import Callable, List, Optional, Tuple

try:
    from docx import Document as DocxDocument
except ImportError:  # pragma: no cover - handled cleanly at extraction time
    DocxDocument = None  # type: ignore[assignment]

try:
    from pypdf import PdfReader
    from pypdf.errors import DependencyError as PdfDependencyError
except ImportError:  # pragma: no cover - handled cleanly at extraction time
    PdfReader = None  # type: ignore[assignment]
    PdfDependencyError = None  # type: ignore[assignment]

from .schemas import (
    DocumentFileType,
    RequirementSourceType,
    UploadedDocumentPayload,
)

MAX_FILES_PER_UPLOAD = 5
MAX_FILE_SIZE_BYTES = 5 * 1024 * 1024  # 5 MB per file
MAX_TOTAL_UPLOAD_BYTES = 15 * 1024 * 1024  # 15 MB batch cap
MAX_EXTRACTED_CHARS_PER_DOC = 18000

ALLOWED_EXTENSIONS: dict[str, DocumentFileType] = {
    ".pdf": "pdf",
    ".docx": "docx",
    ".txt": "txt",
}

ALLOWED_MIME_TYPES = {
    "pdf": {"application/pdf", "application/x-pdf", "application/octet-stream", ""},
    "docx": {
        "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
        "application/zip",
        "application/x-zip-compressed",
        "application/octet-stream",
        "",
    },
    "txt": {
        "text/plain",
        "text/markdown",
        "text/x-markdown",
        "text/csv",
        "text/tab-separated-values",
        "application/txt",
        "application/octet-stream",
        "binary/octet-stream",
        "",
    },
}


class DocumentExtractionError(Exception):
    """Structured document validation/extraction error mapped cleanly to HTTP responses."""

    def __init__(self, detail: str, status_code: int = 422):
        super().__init__(detail)
        self.detail = detail
        self.status_code = status_code


def sanitize_filename(raw_name: Optional[str]) -> str:
    base = os.path.basename((raw_name or "document").replace("\\", "/")).strip()
    cleaned = re.sub(r"[\x00-\x1f<>:\"/\\|?*]+", "_", base).strip(". ")
    if not cleaned:
        return "document.txt"
    return cleaned[:180]


def _normalize_extracted_text(raw_text: str) -> str:
    normalized = raw_text.replace("\r\n", "\n").replace("\r", "\n")
    normalized = re.sub(r"[ \t]+\n", "\n", normalized)
    normalized = re.sub(r"\n{3,}", "\n\n", normalized)
    return normalized.strip()


def _is_missing_pdf_crypto_error(exc: Exception) -> bool:
    if PdfDependencyError is not None and isinstance(exc, PdfDependencyError):
        return True
    return "cryptography" in str(exc).lower()


def _extract_pdf_bytes(filename: str, data: bytes) -> Tuple[str, int]:
    if PdfReader is None:
        raise DocumentExtractionError(
            "PDF extraction dependency (pypdf) is not available on the server.",
            status_code=500,
        )
    if not data.lstrip().startswith(b"%PDF"):
        raise DocumentExtractionError(
            f"'{filename}' is not a valid PDF document (invalid file header).",
            status_code=400,
        )
    try:
        reader = PdfReader(io.BytesIO(data), strict=False)
        if reader.is_encrypted:
            try:
                decrypt_result = reader.decrypt("")
                if decrypt_result == 0:
                    raise DocumentExtractionError(
                        f"'{filename}' is password-protected and cannot be read automatically.",
                        status_code=422,
                    )
            except DocumentExtractionError:
                raise
            except Exception as exc:
                if _is_missing_pdf_crypto_error(exc):
                    raise DocumentExtractionError(
                        f"'{filename}' uses AES encryption, which requires cryptography (pypdf[crypto]) on the server.",
                        status_code=422,
                    ) from exc
                raise DocumentExtractionError(
                    f"'{filename}' is encrypted and could not be unlocked.",
                    status_code=422,
                ) from exc

        pages = list(reader.pages)
        page_count = len(pages)
        pages_text: List[str] = []
        failed_pages = 0
        for page in pages:
            try:
                txt = page.extract_text() or ""
            except Exception as exc:
                if _is_missing_pdf_crypto_error(exc):
                    raise DocumentExtractionError(
                        f"'{filename}' uses AES encryption, which requires cryptography (pypdf[crypto]) on the server.",
                        status_code=422,
                    ) from exc
                failed_pages += 1
                continue
            if txt.strip():
                pages_text.append(txt.strip())

        combined = _normalize_extracted_text("\n\n".join(pages_text))
        if not combined or len(combined) < 3:
            if failed_pages > 0:
                raise DocumentExtractionError(
                    f"Failed to read PDF '{filename}': unreadable page content or unsupported encoding.",
                    status_code=422,
                )
            raise DocumentExtractionError(
                f"No readable text could be extracted from '{filename}' "
                "(it may be an image-only scanned PDF or empty document).",
                status_code=422,
            )
        return combined, max(1, page_count)
    except DocumentExtractionError:
        raise
    except Exception as exc:
        if _is_missing_pdf_crypto_error(exc):
            raise DocumentExtractionError(
                f"'{filename}' uses AES encryption, which requires cryptography (pypdf[crypto]) on the server.",
                status_code=422,
            ) from exc
        raise DocumentExtractionError(
            f"Failed to read PDF '{filename}': file appears corrupted or unsupported.",
            status_code=422,
        ) from exc


def _append_docx_container_text(container, chunks: List[str]) -> None:
    """Extract non-empty paragraphs and deduplicated table rows from a DOCX container."""
    for para in getattr(container, "paragraphs", ()):
        txt = (para.text or "").strip()
        if txt:
            chunks.append(txt)

    for table in getattr(container, "tables", ()):
        for row in table.rows:
            seen_cells = []
            for cell in row.cells:
                cell_txt = re.sub(r"\s+", " ", (cell.text or "").strip())
                if cell_txt and (not seen_cells or seen_cells[-1] != cell_txt):
                    seen_cells.append(cell_txt)
            if seen_cells:
                chunks.append(" | ".join(seen_cells))


def _extract_docx_textbox_lines(root_element) -> List[str]:
    """Extract readable lines from Word drawing/VML textboxes (w:txbxContent), skipping AlternateContent Fallbacks."""
    if root_element is None:
        return []
    lines: List[str] = []
    for node in root_element.iter():
        if not node.tag.endswith("}txbxContent"):
            continue
        # Word wraps both mc:Choice (DrawingML) and mc:Fallback (VML) for the same textbox; skip Fallback.
        parent = node.getparent()
        in_fallback = False
        while parent is not None:
            if parent.tag.endswith("}Fallback"):
                in_fallback = True
                break
            parent = parent.getparent()
        if in_fallback:
            continue
        for para in node.iter():
            if not para.tag.endswith("}p"):
                continue
            parts: List[str] = []
            for child in para.iter():
                if child.tag.endswith("}t") and child.text:
                    parts.append(child.text)
                elif child.tag.endswith("}tab"):
                    parts.append(" ")
                elif child.tag.endswith("}br") or child.tag.endswith("}cr"):
                    parts.append("\n")
            line = re.sub(r"[ \t]+", " ", "".join(parts)).strip()
            if line:
                lines.append(line)
    return lines


def _extract_docx_bytes(filename: str, data: bytes) -> str:
    if DocxDocument is None:
        raise DocumentExtractionError(
            "DOCX extraction dependency (python-docx) is not available on the server.",
            status_code=500,
        )
    bio = io.BytesIO(data)
    if not zipfile.is_zipfile(bio):
        raise DocumentExtractionError(
            f"'{filename}' is not a valid DOCX document (legacy .doc or corrupted file).",
            status_code=400,
        )
    bio.seek(0)
    try:
        doc = DocxDocument(bio)
        chunks: List[str] = []
        seen_elements = set()

        def _append_unique_lines(lines: List[str]) -> None:
            for line in lines:
                if line and line not in chunks:
                    chunks.append(line)

        # Extract headers first, then body content, then footers, preserving unique containers.
        header_containers = []
        footer_containers = []
        for section in doc.sections:
            for hf in (section.header, section.first_page_header, section.even_page_header):
                if hf is not None and not getattr(hf, "is_linked_to_previous", False):
                    el_id = id(hf._element)
                    if el_id not in seen_elements:
                        seen_elements.add(el_id)
                        header_containers.append(hf)
            for hf in (section.footer, section.first_page_footer, section.even_page_footer):
                if hf is not None and not getattr(hf, "is_linked_to_previous", False):
                    el_id = id(hf._element)
                    if el_id not in seen_elements:
                        seen_elements.add(el_id)
                        footer_containers.append(hf)

        for hdr in header_containers:
            _append_docx_container_text(hdr, chunks)
            _append_unique_lines(_extract_docx_textbox_lines(getattr(hdr, "_element", None)))

        _append_docx_container_text(doc, chunks)
        _append_unique_lines(_extract_docx_textbox_lines(getattr(doc.element, "body", None)))

        for ftr in footer_containers:
            _append_docx_container_text(ftr, chunks)
            _append_unique_lines(_extract_docx_textbox_lines(getattr(ftr, "_element", None)))

        combined = _normalize_extracted_text("\n".join(chunks))
        if not combined or len(combined) < 3:
            raise DocumentExtractionError(
                f"DOCX file '{filename}' contains no extractable text.",
                status_code=422,
            )
        return combined
    except DocumentExtractionError:
        raise
    except Exception as exc:
        raise DocumentExtractionError(
            f"Failed to read DOCX '{filename}': file may be corrupted.",
            status_code=422,
        ) from exc


def _extract_txt_bytes(filename: str, data: bytes) -> str:
    if b"\x00" in data[:4096]:
        raise DocumentExtractionError(
            f"'{filename}' appears to contain binary data rather than plain text.",
            status_code=400,
        )
    decoded: Optional[str] = None
    for enc in ("utf-8-sig", "utf-8", "cp1252", "latin-1"):
        try:
            decoded = data.decode(enc)
            break
        except UnicodeDecodeError:
            continue
    if decoded is None:
        raise DocumentExtractionError(
            f"Unable to decode text file '{filename}'. Please save as UTF-8 TXT.",
            status_code=422,
        )
    combined = _normalize_extracted_text(decoded)
    if not combined or len(combined) < 3:
        raise DocumentExtractionError(
            f"Text file '{filename}' is empty or contains no readable requirements.",
            status_code=422,
        )
    return combined


def extract_document_from_bytes(
    *,
    filename: Optional[str],
    content_type: Optional[str],
    data: bytes,
    doc_id: str,
) -> UploadedDocumentPayload:
    """Validate file type, size, and extract clean text from PDF, DOCX, or TXT bytes."""
    clean_name = sanitize_filename(filename)
    _, ext = os.path.splitext(clean_name.lower())
    if ext not in ALLOWED_EXTENSIONS:
        raise DocumentExtractionError(
            f"Unsupported file type for '{clean_name}'. Allowed formats: PDF, DOCX, TXT.",
            status_code=400,
        )

    file_type = ALLOWED_EXTENSIONS[ext]
    mime = (content_type or "").split(";")[0].strip().lower()
    if mime and mime not in ALLOWED_MIME_TYPES[file_type]:
        raise DocumentExtractionError(
            f"Invalid MIME type '{mime}' for '{clean_name}'. Expected {file_type.upper()} document.",
            status_code=400,
        )

    size_bytes = len(data)
    if size_bytes == 0:
        raise DocumentExtractionError(
            f"Uploaded file '{clean_name}' is empty (0 bytes).",
            status_code=422,
        )
    if size_bytes > MAX_FILE_SIZE_BYTES:
        mb_limit = MAX_FILE_SIZE_BYTES // (1024 * 1024)
        raise DocumentExtractionError(
            f"File '{clean_name}' exceeds the {mb_limit} MB per-file size limit.",
            status_code=413,
        )

    page_count: Optional[int] = None
    if file_type == "pdf":
        extracted_text, page_count = _extract_pdf_bytes(clean_name, data)
    elif file_type == "docx":
        extracted_text = _extract_docx_bytes(clean_name, data)
    else:
        extracted_text = _extract_txt_bytes(clean_name, data)

    if len(extracted_text) > MAX_EXTRACTED_CHARS_PER_DOC:
        extracted_text = extracted_text[:MAX_EXTRACTED_CHARS_PER_DOC].rstrip()

    return UploadedDocumentPayload(
        id=doc_id,
        filename=clean_name,
        file_type=file_type,
        size_bytes=size_bytes,
        char_count=len(extracted_text),
        page_count=page_count,
        extracted_text=extracted_text,
    )


def build_combined_request_text(
    manual_text: str,
    documents: List[UploadedDocumentPayload],
) -> str:
    """Combine manually typed text and extracted document texts cleanly without synthetic noise."""
    parts: List[str] = []
    manual_clean = (manual_text or "").strip()
    if manual_clean:
        parts.append(manual_clean)
    for doc in documents:
        doc_text = (doc.extracted_text or "").strip()
        if doc_text:
            parts.append(doc_text)
    return "\n\n".join(parts).strip()


def build_labelled_request_for_llm(
    manual_text: str,
    documents: List[UploadedDocumentPayload],
) -> str:
    """Provide clearly labelled manual vs. document blocks to LLM prompts when documents exist."""
    if not documents:
        return (manual_text or "").strip()
    sections: List[str] = []
    manual_clean = (manual_text or "").strip()
    if manual_clean:
        sections.append(f"=== MANUALLY TYPED REQUIREMENTS ===\n{manual_clean}")
    else:
        sections.append("=== MANUALLY TYPED REQUIREMENTS ===\n(None provided; client uploaded documents only.)")
    for doc in documents:
        sections.append(
            f"=== UPLOADED DOCUMENT ({doc.file_type.upper()}): {doc.filename} ===\n{doc.extracted_text}"
        )
    return "\n\n".join(sections)


def resolve_evidence_provenance(
    evidence: Optional[str],
    manual_text: str,
    documents: List[UploadedDocumentPayload],
    evidence_finder: Callable[[str, Optional[str]], Optional[str]],
) -> Tuple[RequirementSourceType, Optional[str]]:
    """Determine whether an evidence snippet came from manual input, uploaded document(s), or both."""
    if not documents:
        return "manual", None

    in_manual = bool(manual_text.strip() and evidence and evidence_finder(manual_text, evidence))
    matched_docs: List[str] = []
    if evidence:
        for doc in documents:
            if doc.extracted_text and evidence_finder(doc.extracted_text, evidence):
                matched_docs.append(doc.filename)

    if in_manual and matched_docs:
        return "both", ", ".join(matched_docs)
    if matched_docs:
        return "document", ", ".join(matched_docs)
    return "manual", None
