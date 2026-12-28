from __future__ import annotations

import uuid


def new_id(prefix: str) -> str:
    """生成带资源前缀的 ID，例如 ``kb_3f2a...``。"""

    return f"{prefix}_{uuid.uuid4().hex}"
