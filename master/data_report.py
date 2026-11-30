""""Analyse this like a professor": a full report of an uploaded table with charts, findings, conclusion and limits.

All numbers and charts are computed in code (data_stats). The local model only adds an interpretation, and that part is
dropped if it mentions a number the measurements do not contain.
"""

from __future__ import annotations

import asyncio
import html
import re
import statistics
import time
import uuid
from collections.abc import AsyncIterator

from fastapi import UploadFile
from fastapi.responses import StreamingResponse

import chat_stream
import data_stats as ds
import eda
import emoji_policy
from prompt_loader import load_prompt

_DEEP_RE = re.compile(r"analiz et|eğilim|trend|etkisi|etkiliyor|ilişki|korelasyon|sonuca? var|sonuç çıkar|karşılaştır|yorumla|profesör|derinlemesine|ayrıntılı analiz|neden\w* (?:düş|art)", re.IGNORECASE)
INTERPRETER = "qwen3.5:9b"
_COLORS = ("#2563eb", "#ea580c", "#16a34a", "#9333ea", "#dc2626", "#0d9488")


def wants(prompt: str, filename: str) -> bool:
    return filename.lower().endswith((".csv", ".tsv")) and bool(_DEEP_RE.search(prompt)) and not eda._MODEL_RE.search(prompt)


def fmt(value: float) -> str:
    """Turkish number writing: 1.234,5"""
    text = f"{value:,.2f}" if abs(value) < 1000 and value != int(value) else f"{value:,.0f}"
    return text.replace(",", "\x00").replace(".", ",").replace("\x00", ".")


def _strength(r: float) -> str:
    size = abs(r)
    return "çok güçlü" if size >= 0.8 else "güçlü" if size >= 0.6 else "orta" if size >= 0.4 else "zayıf" if size >= 0.2 else "yok denecek kadar"


def _save(svg: str) -> str:
    import multimodal_studio as mms

    name = f"analiz-{time.strftime('%Y%m%d-%H%M%S')}-{uuid.uuid4().hex[:6]}.svg"
    (mms.media_dir() / name).write_text(svg, encoding="utf-8")
    return f"/api/assistant/media/{name}"


def _frame(title: str, body: list[str], low: float, high: float) -> str:
    ticks = "".join(f'<line x1="70" x2="700" y1="{y}" y2="{y}" stroke="#e5e7eb"/><text x="62" y="{y + 4}" text-anchor="end">{fmt(v)}</text>'
                    for y, v in ((320 - i * 66, low + (high - low) * i / 4) for i in range(5)))
    return ('<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 720 380" font-family="system-ui, sans-serif" font-size="12" fill="#374151"><rect width="720" height="380" fill="#ffffff"/>'
            f'<text x="20" y="24" font-size="15" font-weight="600">{html.escape(title)}</text>{ticks}{"".join(body)}</svg>')


def _spot(value: float, low: float, high: float, start: float, length: float) -> float:
    return start + (value - low) / ((high - low) or 1) * length


def line_chart(title: str, labels: list[str], series: dict[str, list[tuple[int, float]]]) -> str:
    values = [v for points in series.values() for _, v in points]
    low, high = min(values) * 0.95 if min(values) > 0 else min(values), max(values) * 1.05
    body = [f'<text x="{_spot(i, 0, max(1, len(labels) - 1), 70, 630)}" y="338" text-anchor="middle" font-size="10">{html.escape(label)}</text>'
            for i, label in enumerate(labels) if len(labels) <= 12 or i % (len(labels) // 10 + 1) == 0]
    for number, (name, points) in enumerate(series.items()):
        color = _COLORS[number % len(_COLORS)]
        path = " ".join(f"{_spot(i, 0, max(1, len(labels) - 1), 70, 630):.1f},{_spot(v, low, high, 320, -264):.1f}" for i, v in points)
        body.append(f'<polyline points="{path}" fill="none" stroke="{color}" stroke-width="2.5"/><rect x="{70 + number * 130}" y="355" width="12" height="12" fill="{color}"/>'
                    f'<text x="{88 + number * 130}" y="365">{html.escape(name[:16])}</text>')
    return _frame(title, body, low, high)


def scatter_chart(x_name: str, y_name: str, xs: list[float], ys: list[float], line: tuple[float, float, float]) -> str:
    low, high, left, right = min(ys) * 0.95, max(ys) * 1.05, min(xs), max(xs)
    body = [f'<circle cx="{_spot(x, left, right, 80, 610):.1f}" cy="{_spot(y, low, high, 320, -264):.1f}" r="4" fill="#2563eb" fill-opacity="0.75"/>' for x, y in zip(xs, ys, strict=True)]
    ends = [(x, line[0] * x + line[1]) for x in (left, right)]
    body.append(f'<line x1="{_spot(ends[0][0], left, right, 80, 610):.1f}" y1="{_spot(ends[0][1], low, high, 320, -264):.1f}" x2="{_spot(ends[1][0], left, right, 80, 610):.1f}" y2="{_spot(ends[1][1], low, high, 320, -264):.1f}" stroke="#ea580c" stroke-width="2"/>')
    body.append(f'<text x="80" y="338">{fmt(left)}</text><text x="690" y="338" text-anchor="end">{fmt(right)}</text><text x="385" y="360" text-anchor="middle">{html.escape(x_name)} (yatay) - {html.escape(y_name)} (dikey)</text>')
    return _frame(f"{x_name} ve {y_name}", body, low, high)


def _overview(table: ds.Table) -> list[str]:
    missing = sum(1 for r in table.rows for v in r.values() if not str(v).strip())
    lines = [f"{len(table.rows)} satır; sayısal sütunlar: {', '.join(table.numeric)}" + (f"; gruplar: {', '.join(table.categories)}" if table.categories else "")
             + (f"; zaman: {table.time} ({table.periods[0]} → {table.periods[-1]})" if table.time else "") + f"; boş hücre: {missing}.", "",
             "| Sütun | Ortalama | Ortanca | Std. sapma | En az | En çok |", "|---|---|---|---|---|---|"]
    for column in table.numeric[:6]:
        values = table.values(column)
        spread = statistics.stdev(values) if len(values) > 1 else 0.0
        lines.append(f"| {column} | {fmt(statistics.fmean(values))} | {fmt(statistics.median(values))} | {fmt(spread)} | {fmt(min(values))} | {fmt(max(values))} |")
    return lines


def _trends(table: ds.Table, columns: list[str]) -> tuple[list[str], list[str]]:
    """(findings, charts) over time, for the whole and for each group of the first category."""
    findings: list[str] = []
    charts: list[str] = []
    if not table.time or len(table.periods) < 3:
        return findings, charts
    groups = table.groups(table.categories[0]) if table.categories else {}
    for column in columns:
        series = {"Toplam": ds.totals(table, column, table.rows), **({k: ds.totals(table, column, v) for k, v in list(groups.items())[:5]} if groups else {})}
        for name, points in series.items():
            line = ds.fit([float(i) for i, _ in points], [v for _, v in points])
            if line is None:
                continue
            first, last = points[0][1], points[-1][1]
            change = f"%{fmt(abs(last - first) / abs(first) * 100)} {'artış' if last >= first else 'azalış'}" if first else "oran hesaplanamaz"
            findings.append(f"{column}, {name}: {fmt(first)} → {fmt(last)} ({change}); dönem başına ortalama {fmt(line[0])} değişim, eğilimin uyumu R² = {fmt(line[2] ** 2)}.")
    main = columns[0]
    shown = {k: ds.totals(table, main, v) for k, v in list(groups.items())[:6]} or {"Toplam": ds.totals(table, main, table.rows)}
    charts.append(f"![{main} zaman içinde]({_save(line_chart(f'{main} — zaman içinde', table.periods, shown))})")
    return findings, charts


def _comparisons(table: ds.Table, columns: list[str]) -> list[str]:
    findings = []
    for category in table.categories[:2]:
        groups = table.groups(category)
        for column in columns:
            means = sorted(((statistics.fmean(v), name, v) for name, rows in groups.items() if (v := table.values(column, rows))), reverse=True)
            if len(means) < 2:
                continue
            (top, top_name, top_values), (low, low_name, low_values) = means[0], means[-1]
            p = ds.difference_p(top_values, low_values)
            shown = "p < 0,001" if p is not None and p < 0.001 else f"p = {p:.3f}".replace(".", ",") if p is not None else ""
            verdict = "" if p is None else f" Permütasyon testi {shown}" + (" (fark tesadüfle açıklanması zor)." if p < 0.05 else " (fark tesadüf olabilir).")
            gap = f" (%{fmt((top - low) / abs(low) * 100)} fazla)" if low else ""
            findings.append(f"{category} bazında ortalama {column}: en yüksek {top_name} {fmt(top)}, en düşük {low_name} {fmt(low)}{gap}.{verdict}")
    return findings


def _relations(table: ds.Table, columns: list[str], causes: list[str]) -> tuple[list[str], list[str]]:
    pairs: list = []
    twins: list[str] = []
    for position, first in enumerate(table.numeric[:6]):
        for second in table.numeric[position + 1 : 6]:
            x, y = (second, first) if second in causes or (first == columns[0] and first not in causes) else (first, second)  # a named cause explains the other
            rows = [r for r in table.rows if ds.number(r.get(x, "")) is not None and ds.number(r.get(y, "")) is not None]
            line = ds.fit(table.values(x, rows), table.values(y, rows))
            if line and abs(line[2]) > 0.995:
                twins.append(f"{x} ile {y} neredeyse aynı şeyi ölçüyor (biri diğerinden hesaplanmış olabilir); ilişki olarak yorumlanmadı.")
            elif line:
                pairs.append((abs(line[2]), x, y, line, rows))
    pairs.sort(key=lambda p: (not (p[1] in columns or p[2] in columns), -p[0]))
    findings, charts = [], []
    for _size, first, second, line, rows in pairs[:3]:
        text = f"{first} ile {second}: r = {fmt(line[2])} ({_strength(line[2])} {'aynı yönlü' if line[2] > 0 else 'ters yönlü'} ilişki); {first} 1 birim artınca {second} ortalama {fmt(line[0])} değişiyor."
        if table.time:
            left = ds.partial_correlation(table.values(first, rows), table.values(second, rows), [float(table.index(r)) for r in rows])
            if left is not None:
                text += f" Zaman eğilimi çıkarılınca r = {fmt(left)}" + (" (ilişki büyük ölçüde zamanla birlikte artmaktan geliyor)." if abs(left) < abs(line[2]) / 2 else " (zaman etkisinden bağımsız olarak da sürüyor).")
        findings.append(text)
    if pairs:
        _size, first, second, line, rows = pairs[0]
        charts.append(f"![{first} ve {second}]({_save(scatter_chart(first, second, table.values(first, rows), table.values(second, rows), line))})")
    return [*findings, *twins], charts


def _unusual(table: ds.Table, columns: list[str]) -> list[str]:
    if not table.time:
        return []
    groups = table.groups(table.categories[0]) if table.categories else {"Toplam": table.rows}
    found = []
    for column in columns:
        for name, rows in groups.items():
            found += [f"{table.periods[i]} {name}: {column} {fmt(seen)}; eğilime göre beklenen yaklaşık {fmt(expected)}." for i, seen, expected in ds.outliers(ds.totals(table, column, rows))]
    return found[:6]


def measure(text: str, prompt: str) -> tuple[str, str]:
    """(report markdown, the plain facts the interpretation may use); ValueError when the file cannot be analysed."""
    rows = eda.rows_of(text)
    if len(rows) < 3:
        raise ValueError("Analiz için en az 3 veri satırı gerekiyor.")
    table = ds.describe(rows)
    if not table.numeric:
        raise ValueError("Dosyada sayısal sütun bulamadım.")
    named = eda.target_of(prompt, table.numeric)
    columns = ([named] if named else []) + [c for c in table.numeric if c != named][: 1 if named else 2]
    trend, trend_charts = _trends(table, columns)
    causes = named_causes(prompt, table.numeric)
    relations, relation_charts = _relations(table, columns, causes)
    compared, unusual = _comparisons(table, columns), _unusual(table, columns)
    sections = (("Zaman eğilimi", trend, trend_charts), ("Gruplar arası fark", compared, []), ("İlişkiler", relations, relation_charts), ("Sıra dışı noktalar", unusual, []))
    report = ["## Veri analizi", "", *_overview(table)]
    facts: list[str] = []
    for title, findings, charts in sections:
        if findings or charts:
            report += ["", f"### {title}", *(f"- {f}" for f in findings), "", *charts]
            facts += findings
    limits = [f"Örneklem {len(rows)} satır" + (f", {len(table.periods)} dönem" if table.time else "") + "; küçük örneklemde sonuçlar kesin sayılmaz.",
              "İlişki neden-sonuç demek değildir; nedensellik için kontrollü bir deneme gerekir.",
              "Dosyada olmayan etkenler (mevsim, fiyat, kampanya gibi) hesaba katılmadı."]
    report += ["", "### Sınırlar", *(f"- {line}" for line in limits)]
    return "\n".join(report), "\n".join(facts)


def named_causes(prompt: str, columns: list[str]) -> list[str]:
    """The columns the request names as the cause: "reklamın (satışa) etkisi" points at reklam_gideri."""
    found = re.search(r"([^\W\d_]{4,})(?:'?[nN]?[ıiuü]n)\s+(?:[^\W\d_]+\s+){0,2}etki", prompt.lower())
    stem = found.group(1)[:5] if found else ""
    return [c for c in columns if stem and c.lower().startswith(stem)]


_NUMBER_RE = re.compile(r"\d+(?:[.,]\d+)*")


def _value(number: str) -> tuple[float, int]:
    """(value, decimals) of a number written the Turkish way: 53.602 is a whole number, 53,13 has two decimals."""
    whole, _, decimals = number.replace(".", "").partition(",")
    return float(f"{whole}.{decimals.replace(',', '') or '0'}"), len(decimals)


def grounded(text: str, facts: str) -> bool:
    """Every number in the interpretation is one of the measurements, as written or with fewer decimals (53,13 -> 53)."""
    known = set(_NUMBER_RE.findall(facts)) | {str(n) for n in range(13)} | {"0,05", "0,001"}  # list numbers, months, the usual thresholds
    values = [_value(n)[0] for n in known]

    def measured(number: str) -> bool:
        value, decimals = _value(number)
        return number in known or any(abs(value - exact) < 10.0**-decimals for exact in values if abs(exact) >= 20)

    return all(measured(n) for n in _NUMBER_RE.findall(re.sub(r"(?m)^\s*\d\.\s", "", text)))


async def _answer(text: str, prompt: str) -> AsyncIterator[str]:
    import workspace_builder as wb

    report, facts = await asyncio.to_thread(measure, text, prompt)
    yield report + "\n\n"
    if not facts:
        return
    try:
        model = await wb.pick_coder_model(INTERPRETER)  # reads Turkish and numbers better than the small coder
        ask = f"Kullanıcının isteği: {prompt}\n\nÖlçülen bulgular:\n{facts}"
        note = ""
        for _attempt in range(2):
            note = (await wb._ollama_generate(model, load_prompt("data_conclusion.txt"), ask, num_predict=1000, temperature=0.1)).strip()
            if note and grounded(note, facts):
                break
            note = ""
    except chat_stream.FAILURES:
        note = ""
    if note:
        yield "### Sonuç ve öneriler (model yorumu)\n" + (note if emoji_policy.wanted(prompt) else emoji_policy.clean(note)) + "\n"
    else:
        yield "_Model yorumu eklenmedi: ölçümlerde olmayan bir sayı kullandı ya da yanıt veremedi. Yukarıdaki bulgular koddan hesaplandı._\n"


def fastpath(prompt: str, file: UploadFile) -> StreamingResponse | None:
    if not wants(prompt, file.filename or ""):
        return None
    raw = file.file.read(20_000_000)
    file.file.seek(0)
    return chat_stream.reply(_answer(raw.decode("utf-8-sig", "replace"), prompt), "veri-analizi", "analiz")
