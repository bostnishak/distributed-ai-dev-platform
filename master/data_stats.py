"""The measurements behind a data analysis, in plain Python: trends, group differences, relationships and outliers.

Nothing here is estimated by a language model. Randomised tests use a fixed seed, so the same file gives the same result.
"""

from __future__ import annotations

import random
import re
import statistics
from dataclasses import dataclass

_DATE_RE = re.compile(r"^(\d{4})[-./](\d{1,2})(?:[-./](\d{1,2}))?$|^(\d{1,2})[-./](\d{1,2})[-./](\d{4})$")
_TIME_NAME_RE = re.compile(r"^(?:tarih|date|ay|month|yil|yıl|year|donem|dönem|hafta|week|gun|gün|day)\b|_(?:tarih|date|ay|yil|yıl)$", re.IGNORECASE)
_ID_RE = re.compile(r"(?i)^(?:id|no|sira|sıra)$|_(?:id|no)$")
_SHUFFLES = 4000


def number(value: object) -> float | None:
    text = str(value).strip().replace(" ", "")
    if not text:
        return None
    if re.fullmatch(r"-?\d{1,3}(?:\.\d{3})+(?:,\d+)?", text):  # 1.234,5
        text = text.replace(".", "").replace(",", ".")
    try:
        return float(text.replace(",", "."))
    except ValueError:
        return None


def period(value: str) -> tuple[int, int, int] | None:
    """A sortable (year, month, day) from the common ways of writing a date or month."""
    found = _DATE_RE.match(value.strip())
    if not found:
        return None
    if found.group(1):
        return int(found.group(1)), int(found.group(2)), int(found.group(3) or 1)
    return int(found.group(6)), int(found.group(5)), int(found.group(4))


@dataclass
class Table:
    rows: list[dict[str, str]]
    numeric: list[str]
    categories: list[str]
    time: str  # "" when there is no time column
    periods: list[str]  # in time order

    def values(self, column: str, rows: list[dict[str, str]] | None = None) -> list[float]:
        return [n for r in (self.rows if rows is None else rows) if (n := number(r.get(column, ""))) is not None]

    def index(self, row: dict[str, str]) -> int:
        return self.periods.index(row[self.time].strip())

    def groups(self, column: str) -> dict[str, list[dict[str, str]]]:
        found: dict[str, list[dict[str, str]]] = {}
        for row in self.rows:
            found.setdefault(str(row.get(column, "")).strip() or "(boş)", []).append(row)
        return found


def describe(rows: list[dict[str, str]]) -> Table:
    columns = [c for c in rows[0] if c]
    filled = {c: [str(r.get(c, "")).strip() for r in rows if str(r.get(c, "")).strip()] for c in columns}
    time = next((c for c in columns if filled[c] and sum(period(v) is not None for v in filled[c]) >= 0.9 * len(filled[c])), "")
    if not time:
        time = next((c for c in columns if _TIME_NAME_RE.search(c) and all(number(v) is not None for v in filled[c])), "")
    numeric = [c for c in columns if c != time and not _ID_RE.search(c) and filled[c] and sum(number(v) is not None for v in filled[c]) >= 0.9 * len(filled[c])]
    categories = [c for c in columns if c not in numeric and c != time and not _ID_RE.search(c) and 1 < len(set(filled[c])) <= 20]
    periods = sorted(set(filled[time]), key=lambda v: period(v) or (number(v) or 0, 0, 0)) if time else []
    return Table(rows, numeric, categories, time, periods)


def fit(xs: list[float], ys: list[float]) -> tuple[float, float, float] | None:
    """(slope, intercept, correlation); None when a side never changes or there are too few points."""
    if len(xs) < 3 or len(set(xs)) < 2 or len(set(ys)) < 2:
        return None
    line = statistics.linear_regression(xs, ys)
    return line.slope, line.intercept, statistics.correlation(xs, ys)


def partial_correlation(xs: list[float], ys: list[float], zs: list[float]) -> float | None:
    """The x-y relationship left after the straight-line effect of z (usually time) is removed from both."""
    first, second = fit(zs, xs), fit(zs, ys)
    if first is None or second is None:
        return None
    rx = [x - (first[0] * z + first[1]) for x, z in zip(xs, zs, strict=True)]
    ry = [y - (second[0] * z + second[1]) for y, z in zip(ys, zs, strict=True)]
    if statistics.pstdev(rx) < 1e-9 or statistics.pstdev(ry) < 1e-9:
        return None
    return statistics.correlation(rx, ry)


def difference_p(first: list[float], second: list[float]) -> float | None:
    """Two-sided permutation test of the difference of means: how often chance alone gives a gap this large."""
    if len(first) < 3 or len(second) < 3:
        return None
    observed = abs(statistics.fmean(first) - statistics.fmean(second))
    pooled, size = [*first, *second], len(first)
    mixer = random.Random(20260101)  # noqa: S311, RUF100  # a reproducible statistical test, not a secret
    total = sum(pooled)
    hits = 0
    for _ in range(_SHUFFLES):
        mixer.shuffle(pooled)
        part = sum(pooled[:size])
        hits += abs(part / size - (total - part) / (len(pooled) - size)) >= observed - 1e-9
    return (hits + 1) / (_SHUFFLES + 1)


def totals(table: Table, column: str, rows: list[dict[str, str]]) -> list[tuple[int, float]]:
    """(period index, sum of the column) for the rows, in time order."""
    found: dict[int, float] = {}
    for row in rows:
        value = number(row.get(column, ""))
        if value is not None and str(row.get(table.time, "")).strip():
            found[table.index(row)] = found.get(table.index(row), 0.0) + value
    return sorted(found.items())


def outliers(series: list[tuple[int, float]]) -> list[tuple[int, float, float]]:
    """(period index, seen, expected) of points far from the series' own straight-line trend."""
    if len(series) < 6:
        return []
    found = []
    for position, (index, value) in enumerate(series):  # each point against the trend of the others, so it cannot hide itself
        others = series[:position] + series[position + 1 :]
        line = fit([float(i) for i, _ in others], [v for _, v in others])
        if line is None:
            continue
        expected = line[0] * index + line[1]
        spread = statistics.pstdev([v - (line[0] * i + line[1]) for i, v in others])
        if spread > 0 and abs(value - expected) > max(3 * spread, 0.1 * abs(expected)):
            found.append((index, value, expected))
    return found
