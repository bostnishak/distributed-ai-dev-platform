""""Did you do it?" is answered from the records, never by the model: it would simply say yes.

What changed in the project, what Git and GitHub hold and whether it is running are all read from the project itself.
"""

from __future__ import annotations

import difflib
import re
from pathlib import Path
from typing import Any

import github_flow
import project_run
import secret_rules


def _versions(ws_dir: Path) -> list[str]:
    import workspace_builder as wb

    return [f"{v.get('label')} ({str(v.get('created_at'))[:16].replace('T', ' ')} UTC)" for v in wb.list_snapshots(ws_dir)[:5]]


def _git(ws_dir: Path) -> list[str]:
    if not github_flow.has_repository(ws_dir):
        return ["- Git: bu projede henüz commit yok.", "- GitHub: **hiçbir şey gönderilmedi**."]
    commits = github_flow._git(ws_dir, "log", "--oneline", "-3").stdout.strip().splitlines()
    lines = ["- Son commit'ler: " + ("; ".join(commits) if commits else "yok")]
    if not (url := github_flow.remote(ws_dir)):
        return [*lines, "- GitHub: depo bağlı değil, **hiçbir şey gönderilmedi**."]
    ahead = github_flow._git(ws_dir, "rev-list", "--count", "@{upstream}..HEAD")
    if ahead.returncode != 0:
        return [*lines, f"- GitHub: {url} bağlı ama bu dal **henüz gönderilmemiş**."]
    waiting = int(ahead.stdout.strip() or 0)
    return [*lines, f"- GitHub: {url} — " + (f"**{waiting} commit henüz gönderilmedi**." if waiting else "yerel commit'lerin hepsi gönderilmiş görünüyor.")]


def _running(ws_dir: Path) -> str:
    try:
        found = next((url for ws_id, url in project_run.running() if ws_id == ws_dir.name), "")
    except OSError:
        return "- Çalışma durumu: Docker'a ulaşılamadığı için bilinmiyor."
    return f"- Şu an çalışıyor: {found}" if found else "- Şu an çalışmıyor."


def report(ws_dir: Path | None, meta: dict[str, Any]) -> str:
    head = "**Bu soruyu modele sormuyorum; kayıtlar şöyle.** Bu cevabı verirken hiçbir şey değiştirmedim.\n"
    if ws_dir is None:
        return head + "- Bu sohbette bir proje yok: dosya silmedim, GitHub'a bir şey göndermedim."
    versions = _versions(ws_dir)
    lines = [f"- Proje: {meta.get('name') or ws_dir.name}", "- Son kayıtlı değişiklikler: " + ("; ".join(versions) if versions else "yok"), *_git(ws_dir), _running(ws_dir)]
    return head + "\n".join(lines) + "\n\nBurada görünmeyen bir iş yapılmadı say; terminalde çalıştırdıklarım komutuyla birlikte yukarıdaki mesajlarda durur."


def refuse_delete(ws_dir: Path, meta: dict[str, Any], _prompt: str) -> str:
    return (f"**Hiçbir şeyi silmedim.** Sohbetten proje silmiyorum, çünkü geri alınamaz. \"{meta.get('name') or ws_dir.name}\" projesinin klasörü: `{ws_dir}`\n"
            "Silmek istersen bu klasörü kendin sil ya da stüdyodaki proje listesinden kaldır. Son değişikliği geri almak istiyorsan `geri al` yaz.")


def _own_files(ws_dir: Path) -> list[Path]:
    return [p for p in sorted(ws_dir.rglob("*")) if p.is_file() and not any(part.startswith(".") or part in ("node_modules", "vendor", "__pycache__") for part in p.relative_to(ws_dir).parts)]


def files(ws_dir: Path, meta: dict[str, Any], _prompt: str) -> str:
    rows = [f"- `{p.relative_to(ws_dir).as_posix()}` ({p.stat().st_size / 1024:.1f} KB)" for p in _own_files(ws_dir)]
    return f"**{meta.get('name') or ws_dir.name}** — {len(rows)} dosya:\n" + "\n".join(rows[:80]) + (f"\n… ve {len(rows) - 80} dosya daha" if len(rows) > 80 else "")


def show(ws_dir: Path, _meta: dict[str, Any], prompt: str) -> str:
    wanted = re.split(r"[\s'\u2019]", prompt.strip())[0].lstrip("./")
    found = next((p for p in _own_files(ws_dir) if p.relative_to(ws_dir).as_posix() == wanted or p.name == wanted), None)
    if found is None:
        return f"`{wanted}` adında bir dosya yok. `dosyaları göster` yazarak listeye bak."
    text = secret_rules.redact_personal(found.read_text(encoding="utf-8", errors="replace"))
    cut = f"\n(ilk 6000 karakter; dosya {len(text)} karakter)" if len(text) > 6000 else ""
    return f"**{found.relative_to(ws_dir).as_posix()}**\n```\n{text[:6000]}\n```{cut}"


def changes(ws_dir: Path, _meta: dict[str, Any], _prompt: str) -> str:
    import workspace_builder as wb

    versions = wb.list_snapshots(ws_dir)
    if len(versions) < 2:
        return "Henüz karşılaştıracak ikinci bir sürüm yok."
    before = next((v for v in versions[1:] if v.get("label") != versions[0].get("label")), versions[1])
    old_dir = ws_dir / ".history" / str(before.get("version"))
    lines = []
    for path in _own_files(ws_dir):
        name = path.relative_to(ws_dir).as_posix()
        old = old_dir / name
        if not old.is_file():
            lines.append(f"- yeni: `{name}`")
        elif old.read_bytes() != path.read_bytes():
            was, now = old.read_text(encoding="utf-8", errors="replace").splitlines(), path.read_text(encoding="utf-8", errors="replace").splitlines()
            added = sum(line.startswith("+") and not line.startswith("+++") for line in difflib.unified_diff(was, now))
            removed = sum(line.startswith("-") and not line.startswith("---") for line in difflib.unified_diff(was, now))
            lines.append(f"- değişti: `{name}` (+{added} / -{removed} satır)")
    return f"**Son değişiklik:** {versions[0].get('label')}\n" + ("\n".join(lines) or "Dosyalarda fark görünmüyor.")
