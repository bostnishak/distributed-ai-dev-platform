""""Did you do it?" is answered from the records, never by the model: it would simply say yes.

What changed in the project, what Git and GitHub hold and whether it is running are all read from the project itself.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

import github_flow
import project_run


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
