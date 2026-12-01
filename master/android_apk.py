"""The web app of a project packaged as an Android APK: a WebView around its files, built in a container without network.

The package is signed with a throw-away key: good for installing on one's own phone, not for a store.
"""

from __future__ import annotations

import hashlib
import html
import logging
import re
import shutil
import subprocess
import tempfile
from pathlib import Path

import process_utils
import secret_rules
from prompt_loader import load_prompt

_log = logging.getLogger(__name__)
IMAGE = "cm6453-android:1"
_SKIP = {".history", ".git", ".data", ".ai-os", "data", "node_modules", "dist"}
_WANTS_RE = re.compile(r"\bandroid\b|\bapk\b|play ?store", re.IGNORECASE)


def wanted(prompt: str) -> bool:
    return bool(_WANTS_RE.search(prompt))


def _docker(args: list[str], timeout: int) -> subprocess.CompletedProcess[str]:
    return subprocess.run(["docker", *args], capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=timeout, check=False)  # noqa: S603, S607, RUF100  # fixed program, own arguments


def available() -> bool:
    """The toolchain image is there, or can be made (that one step downloads from Google and accepts the SDK licence)."""
    import machine

    try:
        if not machine.ensure_docker():
            return False
        return _docker(["image", "inspect", IMAGE], 30).returncode == 0
    except (OSError, subprocess.TimeoutExpired):
        return False


def _stage(ws_dir: Path, stage: Path, label: str) -> None:
    package = "com.cm6453.app" + hashlib.sha1(ws_dir.name.encode()).hexdigest()[:8]  # noqa: S324, RUF100  # a name, not a secret
    web = stage / "assets" / "www"
    for path in secret_rules.project_files(ws_dir):
        relative = path.relative_to(ws_dir)
        if _SKIP & set(relative.parts) or any(part.startswith(".") for part in relative.parts) or secret_rules.secret_file(path):
            continue
        (web / relative).parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(path, web / relative)
    (stage / "src").mkdir(parents=True)
    for name, source in (("MainActivity.java", "android_main.java.txt"), ("Reminder.java", "android_reminder.java.txt")):
        (stage / "src" / name).write_text(load_prompt(source).replace("__PACKAGE__", package) + "\n", encoding="utf-8")
    title = html.escape(" ".join(label.split())[:30] or "Uygulama", quote=True).replace("@", "").replace("\\", "")
    (stage / "AndroidManifest.xml").write_text(load_prompt("android_manifest.xml.txt").replace("__PACKAGE__", package).replace("__LABEL__", title) + "\n", encoding="utf-8")
    (stage / "build.sh").write_bytes((load_prompt("android_build.sh.txt").replace("\r", "") + "\n").encode())


def build(ws_dir: Path, label: str) -> tuple[Path | None, str]:
    """(the APK in the project's dist folder, "") or (None, why there is none)."""
    if not (ws_dir / "index.html").is_file():
        return None, "projede paketlenecek bir web sayfası (index.html) yok"
    if not available():
        return None, f"Android araç imajı ({IMAGE}) yok ya da Docker kapalı"
    with tempfile.TemporaryDirectory(prefix="cm6453_apk_", ignore_cleanup_errors=True) as tmp:
        stage = Path(tmp) / "work"
        stage.mkdir()
        _stage(ws_dir, stage, label)
        done = _docker(["run", "--rm", "--network", "none", *process_utils.container_user(), "--cap-drop", "ALL", "--security-opt", "no-new-privileges:true",
                        "--memory", "2g", "-e", "HOME=/tmp", "-v", f"{stage.resolve()}:/work", IMAGE, "sh", "/work/build.sh"], 600)
        made = stage / "out" / "app.apk"
        if done.returncode != 0 or not made.is_file():
            _log.warning("APK derlenemedi: %s", (done.stderr or done.stdout)[-1500:])
            return None, ((done.stderr or done.stdout).strip().splitlines() or ["derleme hatası"])[-1][:200]
        target = ws_dir / "dist" / "app.apk"
        target.parent.mkdir(exist_ok=True)
        shutil.copyfile(made, target)
        return target, ""


def note(ws_dir: Path, label: str) -> str:
    """One line for the delivery: where the APK is, or why it could not be made."""
    apk, why = build(ws_dir, label)
    if apk is None:
        return f"Eksik: Android paketi (APK) üretilemedi: {why}. Teslim edilen, telefonda tarayıcıdan açılan bir web sayfasıdır."
    size = apk.stat().st_size / 1024
    return (f"Not: Android paketi hazır ({size:.0f} KB, deneme imzalı): [app.apk indir](/api/studio/workspaces/{ws_dir.name}/preview/dist/app.apk). "
            "Telefona kurarken \"bilinmeyen kaynak\" izni istenir; mağazaya yüklenemez. iPhone için paket üretemiyorum.")
