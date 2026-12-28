from __future__ import annotations

import mimetypes
from pathlib import Path

from app.core.errors import bad_request, unsupported_media
from app.rag.chunking import normalize_text

TEXT_EXTENSIONS = {".txt", ".md", ".markdown", ".json", ".csv"}
SUPPORTED_EXTENSIONS = TEXT_EXTENSIONS | {".pdf", ".docx"}


def guess_content_type(filename: str) -> str:
    guessed, _ = mimetypes.guess_type(filename)
    return guessed or "application/octet-stream"


def load_document_text(path: Path) -> str:
    suffix = path.suffix.lower()
    if suffix in TEXT_EXTENSIONS:
        text = _read_text(path)
    elif suffix == ".pdf":
        text = _read_pdf(path)
    elif suffix == ".docx":
        text = _read_docx(path)
    else:
        raise unsupported_media(
            f"不支持的文件类型: {suffix or '(无扩展名)'}",
            code="unsupported_extension",
        )

    text = normalize_text(text)
    if not text:
        raise bad_request(
            "未能从文档中提取到文本（扫描版 PDF/图片型文档需要先做 OCR）",
            code="empty_document",
        )
    return text


def _read_text(path: Path) -> str:
    raw = path.read_bytes()
    for encoding in ("utf-8-sig", "utf-8", "gb18030"):
        try:
            return raw.decode(encoding)
        except UnicodeDecodeError:
            continue
    raise bad_request("无法识别文本编码，请使用 UTF-8 或 GB18030", code="decode_error")


def _read_pdf(path: Path) -> str:
    from pypdf import PdfReader

    try:
        reader = PdfReader(str(path))
        pages = [(page.extract_text() or "").strip() for page in reader.pages]
    except Exception as exc:  # noqa: BLE001 - 第三方解析异常统一转成 400
        raise bad_request(f"PDF 解析失败: {exc}", code="pdf_parse_error") from exc
    return "\n\n".join(page for page in pages if page)


def _read_docx(path: Path) -> str:
    import docx

    try:
        document = docx.Document(str(path))
        parts = [paragraph.text for paragraph in document.paragraphs if paragraph.text.strip()]
        for table in document.tables:
            for row in table.rows:
                cells = [cell.text.strip().replace("\n", " ") for cell in row.cells]
                if any(cells):
                    parts.append(" | ".join(cells))
    except Exception as exc:  # noqa: BLE001
        raise bad_request(f"DOCX 解析失败: {exc}", code="docx_parse_error") from exc
    return "\n\n".join(parts)
