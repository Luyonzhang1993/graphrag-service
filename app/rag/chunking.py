from __future__ import annotations

import re

_CONTROL_CHARS = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f]")
_BOUNDARY_CHARS = ("\n\n", "。", "！", "？", "；", ". ")


def normalize_text(text: str) -> str:
    text = text.replace("\r\n", "\n").replace("\r", "\n")
    text = _CONTROL_CHARS.sub("", text)
    text = re.sub(r"[ \t]+\n", "\n", text)
    text = re.sub(r"\n{3,}", "\n\n", text)
    return text.strip()


def chunk_text(text: str, size: int = 900, overlap: int = 120) -> list[str]:
    """按字符窗口切分，尽量落在段落/句末边界上。"""

    text = normalize_text(text)
    if not text:
        return []

    size = max(100, size)
    overlap = max(0, min(overlap, size // 2))
    length = len(text)
    chunks: list[str] = []
    start = 0

    while start < length:
        end = min(start + size, length)
        if end < length:
            window = text[start:end]
            cut = max(window.rfind(marker) for marker in _BOUNDARY_CHARS)
            if cut >= int(size * 0.55):
                end = start + cut + 1

        piece = text[start:end].strip()
        if piece:
            chunks.append(piece)
        if end >= length:
            break

        next_start = end - overlap
        start = next_start if next_start > start else start + 1

    return chunks
