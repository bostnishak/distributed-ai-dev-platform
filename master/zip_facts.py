"""What a ZIP holds, counted from its table of contents (nothing is unpacked), so "how many files" is never guessed."""

from __future__ import annotations

import io
import zipfile
from collections import Counter
from collections.abc import Callable
from pathlib import PurePosixPath

_SHOWN = 40


def facts(raw: bytes) -> str:
    try:
        with zipfile.ZipFile(io.BytesIO(raw)) as archive:
            names = [info.filename for info in archive.infolist() if not info.is_dir()]
    except (zipfile.BadZipFile, OSError, ValueError, RuntimeError):
        return ""
    kinds = Counter(PurePosixPath(name).suffix.lower() or "(uzantısız)" for name in names)
    listed = "; ".join(f"{kind}: {count}" for kind, count in kinds.most_common(30))
    more = f"\n... ve {len(names) - _SHOWN} dosya daha" if len(names) > _SHOWN else ""
    return (f"--- Koddan SAYILMIŞ ZIP içeriği (bu sayıları aynen kullan) ---\nToplam {len(names)} dosya. Uzantıya göre: {listed}\n"
            + "\n".join(names[:_SHOWN]) + more)


_MAX_INNER = 5
_MAX_INNER_BYTES = 5_000_000


def inner(raw: bytes, extract: Callable[[bytes], str]) -> str:
    """The contents of the archives inside this one (one level)."""
    parts = []
    try:
        with zipfile.ZipFile(io.BytesIO(raw)) as archive:
            nested = [i for i in archive.infolist() if i.filename.lower().endswith(".zip") and i.file_size <= _MAX_INNER_BYTES]
            for info in nested[:_MAX_INNER]:
                data = archive.read(info)
                parts.append(f"--- İç arşiv: {info.filename} ---\n{facts(data)}\n{extract(data)[:4000]}")
    except (zipfile.BadZipFile, OSError, ValueError, TypeError, KeyError, RuntimeError):
        return "\n\n".join(parts)
    return "\n\n".join(parts)


def read(filename: str, raw: bytes, extract: Callable[[bytes], str]) -> str:
    """The counted contents, then the text of the readable files; when those cannot be read, that is said."""
    nested = inner(raw, extract)
    try:
        return f"{facts(raw)}\n\n{extract(raw)}\n\n{nested}"
    except (zipfile.BadZipFile, OSError, ValueError, TypeError, KeyError, RuntimeError) as exc:
        if nested:
            return f"{facts(raw)}\n\n{nested}"
        return f"{facts(raw)}\n\n[ZIP Arşivi: {filename}. Dosya içerikleri OKUNMADI ({exc}); içerik hakkında tahmin yürütme.]"
