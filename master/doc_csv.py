"""A document's table (or its sections, when it has no table) as a CSV file Excel opens correctly."""

from __future__ import annotations

import csv
import io
from pathlib import Path
from typing import Any


def build(out_path: Path, content: Any, labels: dict[str, str]) -> None:
    buffer = io.StringIO()
    writer = csv.writer(buffer, lineterminator="\r\n")
    if content.headers and content.rows:
        width = len(content.headers)
        writer.writerow(content.headers)
        writer.writerows([row[i] if i < len(row) else "" for i in range(width)] for row in content.rows)
    else:
        writer.writerow([labels["section"], labels["content"]])
        writer.writerows([str(s.get("heading") or ""), str(s.get("content") or "")] for s in content.sections if isinstance(s, dict))
    out_path.write_text(buffer.getvalue(), encoding="utf-8-sig")
