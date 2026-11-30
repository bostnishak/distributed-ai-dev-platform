"""Terminal and Git work on this computer, when its owner asks for it in the chat.

Three rules. The command that runs is the one shown to the user: whoever wrote it, anything that does more than read
inside the project waits for a "evet". Some commands never run here
(wiping disks, reading credentials, downloading a script into a shell), whoever wrote them.

Only the computer's owner reaches this (host_gate, checked by the caller).
"""

from __future__ import annotations

import contextlib
import os
import re
import shutil
import subprocess
import tempfile
import time
from pathlib import Path

import psutil

import secret_rules
from prompt_loader import load_prompt

_TIMEOUT_S = 180
_JOB_HOURS = 6
_SHOWN = 4000
_WAIT_S = 900
_MAX_COMMANDS = 30
_SECRET_ENV = re.compile(r"KEY|TOKEN|SECRET|PASSWORD|PASSWD|CREDENTIAL", re.IGNORECASE)
_READS = re.compile(
    r"^(?:git (?:status|log|diff|show|shortlog|blame|remote -v$|branch(?: -a| -v| -vv| --list)?$|tag$|stash list$)"
    r"|gh (?:run (?:list|view)|pr (?:list|view|status|checks)|repo view|issue list)"
    r"|docker (?:ps|images|version|compose ps)|(?:python|node|npm|git|docker|gh) (?:--version|-v)$|dir|ls|pwd|tree|type|cat|get-content)(?:\s|$)",
    re.IGNORECASE,
)
_CHAINING = re.compile(r"[;&|<>`(){}@$%\n]|--output|--ext-diff|--textconv")  # anything that could make a "reading" command do more
_RUNS_CODE = re.compile(r"\b(?:powershell|pwsh|cmd|bash|sh)\b[^\n]*(?:\s-c\b|\s-command\b|\s/c\b|\s-file\b)|\b(?:python|py|node|ruby|perl)\b\s+-[ce]\b", re.IGNORECASE)
_RISKY = re.compile(
    r"reset\s+--hard|push\b.*(?:\s--force|\s-f\b|\s--delete|\s--mirror|\s:)|clean\s+-\w*f|branch\s+-D|filter-branch|filter-repo|rebase|checkout\s+(?:--|\.)|\brestore\b"
    r"|\b(?:rm|rmdir|rd|del|erase|remove-item|ri|clear-content|drop|truncate|kill|taskkill|stop-process)\b|\bprune\b|\bdown\b.*-v|repo\s+delete|stash\s+(?:drop|clear)",
    re.IGNORECASE,
)
_NEVER: tuple[tuple[re.Pattern[str], str], ...] = tuple((re.compile(pattern, re.IGNORECASE), why) for pattern, why in (
    (r"\b(?:format(?:-volume)?\s+[a-z]:|mkfs|diskpart|bcdedit|cipher\s+/w|clear-disk|shutdown|restart-computer|stop-computer)", "diski ya da bilgisayarı etkiliyor"),
    (r"\b(?:rm|rmdir|rd|del|remove-item|ri)\b[^\n]*(?:\s[a-z]:[\\/]?\*?(?=\s|$|\")|\s/\*?(?=\s|$)|\$home\b|\$env:userprofile|%userprofile%|\s~[\\/]?(?=\s|$))", "bütün bir sürücüyü ya da kullanıcı klasörünü siliyor"),
    (r"gh\s+auth\s+(?:token|login|logout|refresh)|git\s+credential|\bcmdkey\b|vaultcmd|[\\/]\.ssh[\\/]|\bid_(?:rsa|ed25519)\b", "parola ya da anahtarlara dokunuyor"),
    (r"\b(?:iex|invoke-expression)\b|-e(?:nc|ncodedcommand)?\s+[A-Za-z0-9+/=]{20,}|\b(?:curl|wget|irm|iwr|invoke-webrequest|invoke-restmethod)\b[^\n]*\|\s*(?:sh|bash|powershell|pwsh|python|cmd)\b",
     "indirileni ya da gizlenmiş bir kodu doğrudan çalıştırıyor"),
    (r"\.git-credentials|\.aws[\\/]|gcloud[\\/]|\.azure[\\/]|\.kube[\\/]|hosts\.yml|credentials\.(?:db|json)|oauth_token|get-clipboard|\benv:(?:\s|$|\*)|gh\s+api\s+user",
     "parola, belirteç ya da ortam değişkenlerini okuyor"),
    (r"(?:\bcurl\b[^\n]*\s(?:-T|--upload-file|-F|--form|-d\s*@|--data\S*\s+@)|(?:invoke-restmethod|invoke-webrequest|\birm\b|\biwr\b)[^\n]*-(?:body|infile)\b|\.downloadfile|\.uploadfile|\bscp\b|\bftp\b)",
     "dosya ya da veriyi dışarı gönderiyor veya indirip kuruyor"),
    (r"register-scheduledtask|currentversion[\\/]run|new-service|\bsc(?:\.exe)?\s+(?:create|delete|config)|stop-service|set-service|\bwsl\s+--unregister|format\.com|vssadmin|wevtutil|clear-eventlog|clear-recyclebin",
     "sisteme kalıcı iz bırakıyor ya da sistem kaydını siliyor"),
    (r"gh\s+repo\s+(?:delete|edit\b[^\n]*visibility)", "GitHub deposunu siliyor ya da görünürlüğünü değiştiriyor"),
    (r"set-mppreference|add-mppreference|netsh\s+advfirewall|set-netfirewall|set-executionpolicy|\bnet\s+(?:user|localgroup)\b|\breg\s+(?:add|delete)\b|\bschtasks\b|\btakeown\b|\bicacls\b",
     "güvenlik ya da sistem ayarlarını değiştiriyor"),
))

_pending: dict[str, tuple[float, list[str]]] = {}
_jobs: dict[str, tuple[subprocess.Popen[bytes], str, Path, float]] = {}
_ASKS_RE = re.compile(r"password|parola|passphrase|username for|\[y/n\]|\(y/n\)|EOFError|NonInteractive|terminal prompts disabled|could not read", re.IGNORECASE)


def refusal(command: str) -> str:
    """Why this command never runs here, or "". Quoting tricks are looked through: r`m, r^m and 'r'+'m' read the same."""
    plain = re.sub(r"[`^]|['\"]\s*\+\s*['\"]", "", command)
    bare = re.sub(r"['\"]", "", plain)
    return next((why for pattern, why in _NEVER if pattern.search(command) or pattern.search(plain) or pattern.search(bare)), "")


# leaving the project folder, its secrets, or showing file contents out of Git's history: asked about even though it "reads"
_BEYOND = re.compile(r"\.\.|(?:^|\s)['\"]?(?:[a-z]:|[\\/~])|\.env\b|\.ssh|credential|secret|\.pem\b|\.key\b|id_rsa|\s-p\b|--patch|\bshow\b.*:|\bblame\b|--no-index|--all\b", re.IGNORECASE)


def only_reads(command: str) -> bool:
    return bool(_READS.match(command.strip())) and not _CHAINING.search(command) and not _BEYOND.search(command)


def _environment(cwd: Path) -> dict[str, str]:
    """The platform's own keys stay here; Git cannot climb out of the folder into another repository."""
    env = {k: v for k, v in os.environ.items() if not _SECRET_ENV.search(k)}
    env.update(GIT_TERMINAL_PROMPT="0", GCM_INTERACTIVE="never", GH_PROMPT_DISABLED="1", GIT_CEILING_DIRECTORIES=str(cwd.parent), GIT_PAGER="cat", PAGER="cat",
               GIT_EDITOR="true", PYTHONIOENCODING="utf-8")
    return env


def run(command: str, cwd: Path, key: str = "") -> str:
    """One command in the folder, in PowerShell on Windows and sh elsewhere; the chat shows exactly what ran.

    One that is still running after the wait goes on in the background; "komut durumu" and "komutu durdur" reach it.
    """
    if why := refusal(command):
        return f"✗ `{command}` — **çalıştırmadım**: {why}. Gerekiyorsa kendi terminalinde sen çalıştır."
    if os.name == "nt":
        args = [shutil.which("powershell") or "powershell", "-NoProfile", "-NonInteractive", "-Command",
                "[Console]::OutputEncoding=[Text.Encoding]::UTF8; $PSDefaultParameterValues['Out-File:Encoding']='utf8'; " + command + "; if (-not $?) { exit 1 }"]
    else:
        args = ["/bin/sh", "-c", command]
    handle, name = tempfile.mkstemp(prefix="cm6453_cmd_", suffix=".log")
    os.close(handle)
    log = Path(name)
    with log.open("wb") as out:
        process = subprocess.Popen(args, cwd=cwd, env=_environment(cwd), stdin=subprocess.DEVNULL, stdout=out, stderr=subprocess.STDOUT)  # noqa: S603, RUF100  # the owner's own command, shown to them
    try:
        code = process.wait(timeout=_TIMEOUT_S)
    except subprocess.TimeoutExpired:
        _jobs[key] = (process, command, log, time.time())
        return f"… `{command}` {_TIMEOUT_S} sn'de bitmedi; **arka planda çalışmaya devam ediyor**. `komut durumu` yazarak bak, `komutu durdur` ile kes.\n```\n{_output(log) or '(henüz çıktı yok)'}\n```"
    output = _output(log)
    log.unlink(missing_ok=True)
    asked = "\nBu komut soru soruyor ya da parola istiyor; sohbetten cevap veremiyorum. Etkileşimsiz seçeneğiyle yaz ya da kendi terminalinde çalıştır." if code and _ASKS_RE.search(output) else ""
    return f"{'✓' if code == 0 else '✗'} `{command}` (çıkış kodu {code})\n```\n{output or '(çıktı yok)'}\n```{asked}"


def _output(log: Path) -> str:
    output = secret_rules.redact_personal(log.read_bytes().decode("utf-8", errors="replace").strip())
    return "...\n" + output[-_SHOWN:] if len(output) > _SHOWN else output


def job(key: str, *, stop: bool = False) -> str:
    """The long command of this conversation: how it stands, or stop it."""
    if key not in _jobs:
        return "Bu sohbette arka planda çalışan bir komut yok."
    process, command, log, started = _jobs[key]
    if process.poll() is None and (stop or time.time() - started > _JOB_HOURS * 3600):
        _kill(process)
        _jobs.pop(key)
        return f"Durdurdum: `{command}`\n```\n{_output(log) or '(çıktı yok)'}\n```"
    if (code := process.poll()) is None:
        return f"`{command}` hâlâ çalışıyor ({int(time.time() - started)} sn).\n```\n{_output(log) or '(henüz çıktı yok)'}\n```"
    _jobs.pop(key)
    return f"{'✓' if code == 0 else '✗'} `{command}` bitti (çıkış kodu {code})\n```\n{_output(log) or '(çıktı yok)'}\n```"


def _kill(process: subprocess.Popen[bytes]) -> None:
    """The shell and everything it started."""
    for child in psutil.Process(process.pid).children(recursive=True):
        with contextlib.suppress(psutil.NoSuchProcess):
            child.kill()
    process.kill()
    process.wait(timeout=20)


def run_all(commands: list[str], cwd: Path, key: str = "") -> str:
    """In order; the first failure stops the rest."""
    replies = []
    for number, command in enumerate(commands):
        replies.append(run(command, cwd, key))
        if replies[-1].startswith(("✗", "…")) and (left := commands[number + 1 :]):
            replies.append("Önceki komut bitmediği ya da başarısız olduğu için şunları çalıştırmadım: " + ", ".join(f"`{c}`" for c in left))
            break
    return "\n\n".join(replies)


def _ask(key: str, commands: list[str], cwd: Path, note: str) -> str:
    _pending[key] = (time.time(), commands)
    listing = "\n".join(commands)
    warning = "\n**Dikkat:** bunlardan biri bir şeyleri silebilir ya da geri alınamaz." if any(_RISKY.search(c) for c in commands) else ""
    if any(_RUNS_CODE.search(c) for c in commands):
        warning += "\n**Dikkat:** bunlardan biri başka bir kod parçası çalıştırıyor; içindekini okumadan onaylama."
    return f"{note}Şu klasörde: `{cwd}`\n```\n{listing}\n```{warning}\nÇalıştırmamı istiyorsan **evet**, istemiyorsan **vazgeç** yaz."


def typed(key: str, command: str, cwd: Path) -> str:
    """A command the user wrote: it runs at once only when it merely reads inside the project; otherwise it asks.

    No list of dangerous words is complete, so nothing that could change or send anything runs without the "evet".
    """
    if refusal(command) or only_reads(command):
        return run(command, cwd, key)
    return _ask(key, [command], cwd, "")


_COMMAND_WORD = re.compile(r"^(?:git|gh|docker|python|py|pip|npm|npx|node|cargo|go|dotnet|javac?|mvn|echo|mkdir|cp|mv|rm|cd|dir|ls|cat|type|copy|move|del|tar|curl|ssh|[A-Z][a-z]+-[A-Za-z]+)(?:\s|$)")


def parse_plan(raw: str) -> list[str]:
    """The commands of the model's answer, all of them: the lines of its code block, or a bare answer made of commands only."""
    block = re.search(r"```[a-zA-Z]*\s*\n(.*?)```", raw, re.DOTALL)
    lines = [line.strip() for line in (block.group(1) if block else raw).splitlines()]
    lines = [line for line in lines if line and not line.startswith("#")]
    if not block and not all(_COMMAND_WORD.match(line) for line in lines):
        return []  # prose, not commands
    return lines


def _branches(cwd: Path) -> str:
    """"şu anki: x; hepsi: x, y" so the model names real branches."""
    git = shutil.which("git")
    if not git or not (cwd / ".git").is_dir():
        return "yok (önce `git init -b main`)"
    done = subprocess.run([git, "branch", "--format=%(HEAD)%(refname:short)"], cwd=cwd, env=_environment(cwd), capture_output=True, text=True, encoding="utf-8", timeout=20, check=False)  # noqa: S603, RUF100  # fixed command
    names = done.stdout.split()
    current = next((n[1:] for n in names if n.startswith("*")), "")
    return f"var; şu anki dal: {current or 'henüz yok'}; dallar: {', '.join(n.lstrip('*') for n in names) or 'henüz yok'}"


def instruction(cwd: Path) -> str:
    names = ", ".join(sorted(p.name for p in cwd.iterdir() if not p.name.startswith(".workspace"))[:60]) or "(boş)"
    shell = "Windows PowerShell 5.1 (&& kullanma)" if os.name == "nt" else "sh"
    return load_prompt("shell_plan.txt").replace("__SHELL__", shell).replace("__FILES__", names).replace("__GIT__", _branches(cwd))


def propose(key: str, raw: str, cwd: Path) -> str:
    """The model's commands: read-only ones run, anything else waits for the user's yes."""
    commands = parse_plan(raw)
    if not commands:
        return "Bunu komutlara çeviremedim. Ne yapılacağını biraz daha açık yaz ya da komutu kendin ver: `komut çalıştır: git status`."
    if len(commands) > _MAX_COMMANDS:  # a cut-off job would look finished
        return f"Bu iş {len(commands)} komut gerektiriyor; tek seferde en fazla {_MAX_COMMANDS} gösterip çalıştırıyorum, yarım iş yapmamak için hiçbirini çalıştırmadım. İsteği parçalara böl."
    if blocked := [f"`{c}` ({why})" for c in commands if (why := refusal(c))]:
        return "**Çalıştırmayacağım:** " + ", ".join(blocked) + "."
    if all(only_reads(c) for c in commands):
        return run_all(commands, cwd, key)
    return _ask(key, commands, cwd, "Bunun için şu komutları öneriyorum. ")


def waiting(key: str) -> bool:
    entry = _pending.get(key)
    return entry is not None and time.time() - entry[0] < _WAIT_S


def answer(key: str, cwd: Path, *, yes: bool) -> str:
    _, commands = _pending.pop(key)
    return run_all(commands, cwd, key) if yes else "Vazgeçtim, hiçbir komut çalışmadı."
