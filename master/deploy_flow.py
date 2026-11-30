"""Deploys the conversation's project to the user's own server over SSH, with the keys already set up on this computer.

The project goes as one archive; the server builds and starts it with Docker Compose. Nothing is typed in: no password
is asked for, and a server this computer has never met is refused instead of being trusted automatically. The app
listens only on the server itself unless the user asks for it to be public.
"""

from __future__ import annotations

import io
import re
import shutil
import subprocess
import tarfile
from pathlib import Path

import ci_flow
import secret_rules
import service_database
from prompt_loader import load_prompt
from workspace_builder_ops import META_FILENAME

_TARGET_RE = re.compile(r"(?<![\w.-])([A-Za-z_][\w.-]*)@([A-Za-z0-9][\w.-]*)(?::(\d{2,5}))?")
_PORT_RE = re.compile(r"\bport\w*\s*[:=]?\s*(\d{2,5})")
_SKIP = {".history", ".git", ".data", "data", "node_modules", "__pycache__", ".env", META_FILENAME}
_FILE = "compose.deploy.yml"
EXTRA_SSH_OPTIONS: tuple[str, ...] = ()  # tests point ssh at their own key and known-hosts file


def target_of(text: str) -> tuple[str, str]:
    """("user@host", ssh port) named in the message, or ("", "")."""
    found = _TARGET_RE.search(text)
    return (f"{found[1]}@{found[2]}", found[3] or "22") if found else ("", "")


def options_of(text: str) -> tuple[int, bool]:
    """(port the app gets on the server, whether it is open to everyone)."""
    named = _PORT_RE.search(text.lower())
    port = int(named[1]) if named and 1 <= int(named[1]) <= 65535 else 8080
    return port, "herkese açık" in text.lower()


def folder_name(name: str) -> str:
    plain = name.replace("İ", "i").replace("ı", "i").lower().translate(str.maketrans("çğöşü", "cgosu"))
    return re.sub(r"[^a-z0-9]+", "-", plain).strip("-")[:40] or "proje"


def compose(steps: dict[str, str], port: int, *, public: bool) -> str:
    """The server's compose file: the app, its data volume and, when the service needs one, its database."""
    bind = "0.0.0.0" if public else "127.0.0.1"  # noqa: S104, RUF100  # every address only when the user asks for it
    static, database = steps["kind"] == "static", steps.get("database") or ""
    lines = ["services:", "  app:", "    build: .", f'    ports: ["{bind}:{port}:{80 if static else 8080}"]', "    restart: unless-stopped"]
    volumes = [] if static else ["appdata"]
    if not static:
        lines += ['    volumes: ["appdata:/data"]', "    environment:", '      WEBHOOK_SECRET: "${APP_SECRET}"', '      PAYMENT_API_KEY: "${APP_SECRET}"']
    if database:
        server = service_database.SERVERS[database]
        lines += [f'      DATABASE_URL: "{service_database.url(database, "${DB_PASSWORD}")}"', "    depends_on: [db]",
                  "  db:", f"    image: {server.image}", "    restart: unless-stopped", "    environment:",
                  f'      {server.password_env}: "${{DB_PASSWORD}}"', f"      {server.database_env}: app", f'    volumes: ["dbdata:{server.folder}"]']
        volumes.append("dbdata")
    if volumes:
        lines += ["volumes:", *(f"  {name}:" for name in volumes)]
    return "\n".join(lines) + "\n"


def archive(ws_dir: Path, files: dict[str, str]) -> bytes:
    """The project without its local data and history, plus the deployment files."""
    buffer = io.BytesIO()
    with tarfile.open(fileobj=buffer, mode="w:gz") as tar:
        for path in sorted(ws_dir.rglob("*")):
            inside = path.relative_to(ws_dir)
            if path.is_file() and not path.is_symlink() and not _SKIP.intersection(inside.parts) and inside.as_posix() not in files and not secret_rules.secret_file(path):
                tar.add(path, arcname=inside.as_posix())
        for name, text in files.items():
            data = text.encode("utf-8")
            info = tarfile.TarInfo(name)
            info.size = len(data)
            tar.addfile(info, io.BytesIO(data))
    return buffer.getvalue()


def _ssh(target: str, ssh_port: str, command: str, data: bytes | None = None, timeout_s: float = 600) -> tuple[int, str]:
    exe = shutil.which("ssh")
    if not exe:
        raise OSError("Bu bilgisayarda `ssh` bulunamadı (Windows: Ayarlar > İsteğe bağlı özellikler > OpenSSH İstemcisi).")
    args = [exe, "-o", "BatchMode=yes", "-o", "ConnectTimeout=15", *EXTRA_SSH_OPTIONS, "-p", ssh_port, target, command]
    try:
        done = subprocess.run(args, input=data or b"", capture_output=True, timeout=timeout_s, check=False)  # noqa: S603, RUF100  # target is validated, the command is ours
    except subprocess.TimeoutExpired as exc:
        raise OSError("Sunucu zamanında yanıt vermedi.") from exc
    return done.returncode, (done.stdout + done.stderr).decode("utf-8", errors="replace").strip()


def _why(target: str, ssh_port: str, output: str) -> str:
    low = output.lower()
    if "host key verification failed" in low:
        return f"Bu sunucu bilgisayarında tanınmıyor. Güvenlik için kendim onaylamıyorum: bir kez kendin bağlanıp parmak izini kontrol et: `ssh -p {ssh_port} {target}`"
    if "permission denied" in low:
        return "Sunucu girişi reddetti. Parola yazdırmıyorum; SSH anahtarını sunucuya ekle: " + "`ssh-keygen` sonra açık anahtarı sunucudaki `~/.ssh/authorized_keys` dosyasına koy."
    if "could not resolve" in low or "connection refused" in low or "timed out" in low:
        return f"Sunucuya ulaşılamadı:\n```\n{output[-300:]}\n```"
    return f"```\n{output[-700:]}\n```"


def deploy(ws_dir: Path, meta: dict, prompt: str) -> str:
    target, ssh_port = target_of(prompt)
    if not target:
        return load_prompt("deploy_guide.txt")
    if inside := [(name, why) for name, why in secret_rules.findings(ws_dir) if not secret_rules.secret_file(ws_dir / name) and name.split("/")[0] not in _SKIP]:
        listed = "\n".join(f"- `{name}`: {why}" for name, why in inside[:12])
        return f"**Dağıtılmadı:** kodun içinde gizli bilgi var:\n{listed}\nOrtam değişkenine taşıyıp tekrar iste."
    steps = ci_flow.plan(ws_dir, meta)
    port, public = options_of(prompt)
    folder = f"apps/{folder_name(str(meta.get('name') or ws_dir.name))}"
    code, output = _ssh(target, ssh_port, "docker compose version", timeout_s=40)
    if code != 0:
        hint = "Sunucuda Docker ve Compose kurulu olmalı: https://docs.docker.com/engine/install/" if "not found" in output.lower() or "not a docker command" in output.lower() else _why(target, ssh_port, output)
        return f"**Dağıtılmadı.** {hint}"
    data = archive(ws_dir, {"Dockerfile": ci_flow.dockerfile(steps), _FILE: compose(steps, port, public=public)})
    # the secrets are made once on the server and stay there; $(...) runs in the server's shell
    command = (f"set -e; mkdir -p {folder}; cd {folder}; tar -xzf -; "
               "if [ ! -f .env ]; then umask 077; r() { head -c 24 /dev/urandom | od -An -tx1 | tr -d ' \\n'; }; "
               "printf 'DB_PASSWORD=%s\\nAPP_SECRET=%s\\n' \"$(r)\" \"$(r)\" > .env; fi; "
               f"docker compose -f {_FILE} up -d --build")
    code, output = _ssh(target, ssh_port, command, data)
    if code != 0:
        return f"**Dağıtım başarısız.**\n{_why(target, ssh_port, output)}"
    path = "/" if steps["kind"] == "static" else "/health"
    address = f"http://127.0.0.1:{port}{path}"
    check = f"for i in $(seq 1 90); do (curl -fs {address} || wget -qO- {address}) 2>/dev/null && exit 0; sleep 2; done; cd {folder}; docker compose -f {_FILE} logs --tail 15; exit 1"
    code, output = _ssh(target, ssh_port, check, timeout_s=260)
    if code != 0:
        return f"**Kuruldu ama yanıt vermiyor.** Sunucudaki kayıtlar:\n```\n{output[-700:]}\n```"
    host = target.split("@", 1)[1]
    reach = f"Herkese açık: http://{host}:{port} (güvenlik duvarında {port} portu açık olmalı; HTTPS yok)." if public else (
        f"Yalnız sunucunun içinden açık (güvenli varsayılan). Buradan görmek için: `ssh -p {ssh_port} -L {port}:127.0.0.1:{port} {target}` sonra http://127.0.0.1:{port}\n"
        "Herkese açmak istersen komutun sonuna `herkese açık` ekle.")
    screen = "\nNot: `ui/` yönetim ekranı yalnız bu bilgisayardaki çalıştırmada sunulur; sunucuda API çalışır." if (ws_dir / "ui" / "index.html").is_file() else ""
    held = sorted(p.relative_to(ws_dir).as_posix() for p in secret_rules.project_files(ws_dir) if secret_rules.secret_file(p))
    screen += f"\nGüvenlik için sunucuya gönderilmedi: {', '.join(f'`{h}`' for h in held[:8])}." if held else ""
    return (f"**Dağıtıldı:** `{target}:{folder}` — sunucuda `{address}` yanıt verdi.\n{reach}{screen}\n"
            f"Durdurmak için sunucuda: `cd {folder} && docker compose -f {_FILE} down` (veriler kalır).")
