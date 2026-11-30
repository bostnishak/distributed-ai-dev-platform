"""Commits the conversation's project and sends it to GitHub, with the computer owner's own Git sign-in.

Each project is its own repository. A new GitHub repository is private unless the user asks otherwise, nothing is sent
while a secret is found in the files, and the platform never asks for or stores a password or token.
"""

from __future__ import annotations

import os
import re
import shutil
from pathlib import Path

import process_utils
import secret_rules
from prompt_loader import load_prompt
from workspace_builder_ops import META_FILENAME

_IGNORE = ("data/", ".data/", ".history/", ".env", "__pycache__/", "node_modules/", "bin/", "obj/", "dist/", "build/", META_FILENAME, ".deps/")
_URL_RE = re.compile(r"https://github\.com/[\w.-]+/[\w.-]+|git@github\.com:[\w.-]+/[\w.-]+")


def guide() -> str:
    return load_prompt("github_guide.txt")


def repository_url(text: str) -> str:
    found = _URL_RE.search(text)
    return found.group(0).rstrip(".") if found else ""


def _run(program: str, args: list[str], cwd: Path | None = None, timeout_s: float = 60) -> process_utils.ProcessResult:
    exe = shutil.which(program)
    if not exe:
        raise OSError(f"{program} kurulu değil")
    quiet = {**os.environ, "GIT_TERMINAL_PROMPT": "0", "GCM_INTERACTIVE": "never", "GH_PROMPT_DISABLED": "1"}  # never wait for typing
    return process_utils.run_process([exe, *args], cwd=cwd, timeout_s=timeout_s, env=quiet)


def _git(ws_dir: Path, *args: str, timeout_s: float = 60) -> process_utils.ProcessResult:
    return _run("git", list(args), cwd=ws_dir, timeout_s=timeout_s)


def signed_in() -> bool:
    try:
        return _run("gh", ["auth", "status", "--hostname", "github.com"], timeout_s=20).returncode == 0
    except OSError:
        return False


def has_repository(ws_dir: Path) -> bool:
    return (ws_dir / ".git").is_dir()


def _prepare(ws_dir: Path) -> str:
    """The project's own repository with its ignore list; "" or why it cannot be prepared."""
    if not shutil.which("git"):
        return "Git kurulu değil: https://git-scm.com/downloads"
    if not has_repository(ws_dir):
        _git(ws_dir, "init", "-b", "main")
    ignore = ws_dir / ".gitignore"
    lines = ignore.read_text(encoding="utf-8").splitlines() if ignore.is_file() else []
    missing = [entry for entry in (*_IGNORE, *secret_rules.SECRET_FILES, "!.env.example") if entry not in lines]
    if missing:
        ignore.write_text("\n".join([*lines, *missing]) + "\n", encoding="utf-8")
    _git(ws_dir, "rm", "--cached", "--quiet", "--ignore-unmatch", META_FILENAME)  # the platform's own notes never go to the project's history
    shared_name = _run("git", ["config", "--global", "user.name"], timeout_s=15).stdout.strip()
    if shared_name:  # earlier studio snapshots set a placeholder author; the user's own identity is used instead
        for key in ("user.name", "user.email"):
            _git(ws_dir, "config", "--unset", key)
    elif not _git(ws_dir, "config", "user.name").stdout.strip():
        return "Git seni henüz tanımıyor (user.name / user.email ayarlı değil)."
    return ""


def would_leak(ws_dir: Path) -> list[tuple[str, str]]:
    """The secrets among the files Git would send: those of the working tree and those already in its history."""
    found = secret_rules.findings(ws_dir)
    if not has_repository(ws_dir):  # the files that are secret by their name are ignored as soon as the repository is made
        return [(name, why) for name, why in found if why != "gizli dosya"]
    sent = [(name, why) for name, why in found if _git(ws_dir, "check-ignore", "-q", "--no-index", name).returncode != 0]
    earlier = _git(ws_dir, "log", "--all", "--pretty=format:", "--name-only").stdout.split("\n")
    old = {name.strip() for name in earlier if name.strip() and secret_rules.secret_file(ws_dir / name.strip()) == "gizli dosya"}
    old |= _in_history(ws_dir)
    return sent + [(name, "geçmiş commit'lerde gizli bilgi duruyor") for name in sorted(old) if name not in {n for n, _ in sent}]


def _in_history(ws_dir: Path) -> set[str]:
    """Files whose earlier versions added a secret value."""
    name, added, found = "", [], set()
    patch = _git(ws_dir, "log", "--all", "-p", "--no-color", "--unified=0", timeout_s=90).stdout
    for line in [*patch.split("\n"), "+++ b/"]:
        if line.startswith("+++ "):
            if name and secret_rules.in_text("\n".join(added), Path(name).suffix.lower()):
                found.add(name)
            name, added = line[6:].strip(), []
        elif line.startswith("+"):
            added.append(line[1:])
    return found


def refusal(ws_dir: Path) -> str:
    """Why nothing is sent, or ""."""
    if not (found := would_leak(ws_dir)):
        return ""
    listed = "\n".join(f"- `{name}`: {why}" for name, why in found[:12])
    return (f"**Göndermedim:** şu dosyalarda gizli bilgi var:\n{listed}\nParola ve anahtarı koddan çıkarıp ortam değişkenine taşı, dosyayı sil ya da `.gitignore`'a ekle, sonra tekrar iste. "
            "Geçmiş commit'te kaldıysa o anahtarı değiştirmen gerekir.")


def commit(ws_dir: Path, message: str) -> str:
    """"" when nothing changed, otherwise the short hash and subject of the new commit; OSError says why it failed."""
    if problem := _prepare(ws_dir):
        raise OSError(problem)
    _git(ws_dir, "add", "-A")
    for name, _why in secret_rules.findings(ws_dir):  # a secret never enters the history, so it cannot leave with it later
        _git(ws_dir, "reset", "-q", "--", name)
    if _git(ws_dir, "diff", "--cached", "--quiet").returncode == 0:
        return ""
    subject = " ".join(message.split())[:72] or "Proje güncellendi"
    done = _git(ws_dir, "commit", "-m", subject)
    if done.returncode != 0:
        raise OSError(f"Commit yapılamadı: {(done.stderr or done.stdout)[-400:]}")
    return f"{_git(ws_dir, 'rev-parse', '--short', 'HEAD').stdout.strip()} {subject}"


def remote(ws_dir: Path) -> str:
    return _git(ws_dir, "remote", "get-url", "origin").stdout.strip() if has_repository(ws_dir) else ""


def _web_address(url: str) -> str:
    return url.replace("git@github.com:", "https://github.com/").removesuffix(".git")


def _slug(name: str) -> str:
    plain = name.replace("İ", "i").replace("ı", "i").lower().translate(str.maketrans("çğöşü", "cgosu"))
    return re.sub(r"[^a-z0-9]+", "-", plain).strip("-")[:60] or "proje"


def _push(ws_dir: Path) -> str:
    if said := refusal(ws_dir):
        return said
    done = _git(ws_dir, "push", "-u", "origin", "HEAD", timeout_s=120)
    if done.returncode == 0:
        return f"Gönderildi: {_web_address(remote(ws_dir))}"
    error = (done.stderr or done.stdout)[-500:]
    if re.search(r"repository .*not found|not found", error, re.IGNORECASE):
        return (f"**Gönderilemedi: {_web_address(remote(ws_dir))} adresinde bir depo yok** (ya da erişimin yok). Önce depoyu aç (https://github.com/new ya da `github deposu aç`), "
                f"sonra tekrar `github'a at` yaz.\n```\n{error}\n```")
    if re.search(r"authentication|could not read|permission|403|denied", error, re.IGNORECASE):
        return f"Gönderilemedi: GitHub girişi ya da depo yetkisi yok.\n```\n{error}\n```\n{guide()}"
    return f"Gönderilemedi (depoda bende olmayan değişiklikler olabilir):\n```\n{error}\n```"


def publish(ws_dir: Path, name: str, message: str, *, url: str = "", create: str = "") -> str:
    """Commit and push; the reply for the chat.

    A repository is opened on GitHub only when the user asks for that: `create` is "private" or "public" then.
    """
    if has_repository(ws_dir) and (problem := _prepare(ws_dir)):
        return f"{problem}\n\n{guide()}"
    if said := refusal(ws_dir):  # before anything is created or committed
        return said
    try:
        made = commit(ws_dir, message)
    except OSError as exc:
        return f"{exc}\n\n{guide()}"
    done = [f"Commit: `{made}`" if made else "Yeni değişiklik yoktu; var olan commit'ler kullanılıyor."]
    if url:
        _git(ws_dir, "remote", "remove", "origin")
        _git(ws_dir, "remote", "add", "origin", url)
    if remote(ws_dir):
        return "\n\n".join([*done, _push(ws_dir)])
    if not signed_in():
        return "\n\n".join([*done, "**Gönderilmedi: bu projenin bir GitHub deposu yok ve GitHub bağlı değil.** Commit bilgisayarında hazır; göndermek için:", guide()])
    if not create:
        return "\n\n".join([*done, "**Gönderilmedi: bu projenin GitHub'da bir deposu yok, önce depo açılmalı.** İki yol var:\n"
                            f"- `github deposu aç` yaz: `{_slug(name)}` adında **gizli** bir depo açıp gönderirim (`herkese açık depo aç` dersen açık olur).\n"
                            "- https://github.com/new adresinden kendin aç, sonra `github deposu: https://github.com/kullanici/depo` yaz."])
    visibility = "--public" if create == "public" else "--private"
    created = _run("gh", ["repo", "create", _slug(name), visibility, "--source", str(ws_dir), "--remote", "origin"], cwd=ws_dir, timeout_s=90)
    if created.returncode != 0:
        return "\n\n".join([*done, f"Depo açılamadı:\n```\n{(created.stderr or created.stdout)[-400:]}\n```\nBaşka bir adla boş depo açıp `github deposu: <adres>` yazabilirsin."])
    done.append(f"Yeni {'herkese açık' if create == 'public' else 'gizli (private)'} depo açıldı.")
    return "\n\n".join([*done, _push(ws_dir)])


def after_change(ws_dir: Path, request: str, *, push: bool) -> str:
    """After a change made from the chat: record it in the project's repository, and send it when asked to."""
    if not has_repository(ws_dir):
        return ""
    try:
        made = commit(ws_dir, request)
        if not made:
            return ""
        return f"Commit: `{made}`" + (f" · {_push(ws_dir)}" if push and remote(ws_dir) else "")
    except OSError as exc:
        return f"Commit yapılamadı: {exc}"
