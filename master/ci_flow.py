"""CI/CD for the conversation's project: Dockerfile, compose and a GitHub Actions workflow, the same steps run here,
and the state of the real pipeline once the project has a repository.

Publishing an image or deploying to a server needs the user's own accounts; the files say where those go.
"""

from __future__ import annotations

import shutil
import tempfile
from pathlib import Path

import github_flow
import process_utils
import secret_rules
import service_database
import service_run
from prompt_loader import load_prompt
from workspace_builder_ops import META_FILENAME

_PYTHON_APP = "python:3.12-slim"


def plan(ws_dir: Path, meta: dict) -> dict[str, str]:
    """{"image","build","start","test","kind"} of the project; ValueError when there is nothing to pipeline."""
    if service := meta.get("service"):
        language = service_run.LANGUAGES[service["language"]]
        return {"kind": "service", "image": language.image, "build": language.build, "start": language.start, "test": "python test_api.py http://127.0.0.1:8080",
                "database": str(service.get("database") or "")}
    if meta.get("file_app"):
        return {"kind": "fileapp", "image": _PYTHON_APP, "build": "pip install -r requirements.txt", "start": "uvicorn app:app --host 0.0.0.0 --port 8080",
                "test": f"python check.py {meta['file_app']}"}
    if meta.get("web_database"):
        return {"kind": "web", "image": _PYTHON_APP, "build": "python -m py_compile server.py", "start": "python server.py",
                "test": "python -c \"import urllib.request as u; u.urlopen('http://127.0.0.1:8080/health')\""}
    if (ws_dir / "index.html").is_file():
        return {"kind": "static", "image": "node:22-slim", "build": "for f in $(find . -name '*.js' -not -path './.*'); do node --check \"$f\" || exit 1; done",
                "start": "", "test": "test -s index.html"}
    raise ValueError("Bu proje için otomatik bir boru hattı kuramıyorum (web sayfası, servis ya da dosya uygulaması değil).")


def dockerfile(steps: dict[str, str]) -> str:
    if steps["kind"] == "static":
        return "FROM nginx:1.27-alpine\nCOPY . /usr/share/nginx/html\nEXPOSE 80\n"
    run = "pip install --no-cache-dir -r requirements.txt" if steps["kind"] == "fileapp" else steps["build"]
    base = f'FROM {steps["image"]}\n'
    if key := next((k for k in service_run.TOOLCHAINS if service_run.LANGUAGES[k].image == steps["image"]), ""):
        base = service_run.toolchain_file(key)  # the same recipe, so the image builds on any computer
    if database := steps.get("database"):
        run = f"pip install --no-cache-dir '{service_database.SERVERS[database].driver}' && {run}"
    quoted = steps["start"].replace('"', '\\"')
    return f'{base}WORKDIR /app\nCOPY . .\nRUN {run}\nENV PORT=8080 DATA_DIR=/data\nVOLUME ["/data"]\nEXPOSE 8080\nCMD ["sh", "-c", "{quoted}"]\n'


def write_dockerfile(ws_dir: Path, meta: dict) -> None:
    (ws_dir / "Dockerfile").write_text(dockerfile(plan(ws_dir, meta)), encoding="utf-8")


def compose(steps: dict[str, str]) -> str:
    inside = 80 if steps["kind"] == "static" else 8080
    data = "" if steps["kind"] == "static" else '    volumes: ["appdata:/data"]\n'
    tail = "" if steps["kind"] == "static" else "volumes:\n  appdata:\n"
    return f'services:\n  app:\n    build: .\n    ports: ["127.0.0.1:8080:{inside}"]\n{data}    restart: unless-stopped\n{tail}'


def _database_step(kind: str) -> str:
    """The database server the workflow starts before the service; its password exists only for that run."""
    server = service_database.SERVERS[kind]
    options = " ".join(f'-e "{option}"' for option in service_database.server_options(kind, "$DB_PASSWORD")[1::2])
    return load_prompt("ci_database.yml").replace("__OPTIONS__", options).replace("__IMAGE__", server.image).replace("__PING__", server.ping)


def workflow(steps: dict[str, str]) -> str:
    quoted = f"{steps['build']} && {steps['test']}".replace("'", '"')
    if steps["kind"] == "static":
        test = load_prompt("ci_test_static.yml").replace("__IMAGE__", steps["image"]).replace("__COMMAND__", quoted)
    elif steps["kind"] == "fileapp":
        test = load_prompt("ci_test_build.yml") + load_prompt("ci_test_fileapp.yml").replace("__COMMAND__", steps["test"])
    else:
        name, command = ("Davranış testleri", steps["test"]) if steps["kind"] == "service" else ("Sağlık denetimi", "curl -fs http://127.0.0.1:8080/health")
        server = load_prompt("ci_test_server.yml").replace("__NAME__", name).replace("__COMMAND__", command)
        database = steps.get("database") or ""
        test = load_prompt("ci_test_build.yml") + (_database_step(database) if database else "")
        test += server.replace("__OPTIONS__", ' --network appnet -e "DATABASE_URL=' + service_database.url(database, "$DB_PASSWORD") + '"' if database else "")
    return load_prompt("ci_workflow.yml").replace("__TEST__", test)


def write(ws_dir: Path, meta: dict) -> str:
    steps = plan(ws_dir, meta)
    (ws_dir / "Dockerfile").write_text(dockerfile(steps), encoding="utf-8")
    hidden = "".join(f"**/{pattern}\n" for pattern in secret_rules.SECRET_FILES)
    (ws_dir / ".dockerignore").write_text(f".git\n.data\n.history\ndata\n{META_FILENAME}\n{hidden}", encoding="utf-8")
    if not (ws_dir / "docker-compose.yml").is_file():
        (ws_dir / "docker-compose.yml").write_text(compose(steps), encoding="utf-8")
    folder = ws_dir / ".github" / "workflows"
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "ci.yml").write_text(workflow(steps), encoding="utf-8")
    return ("**CI/CD dosyaları yazıldı:** `Dockerfile`, `.dockerignore`, `docker-compose.yml`, `.github/workflows/ci.yml`.\n"
            "- Her gönderimde: derle, çalıştır, test et.\n- `main` dalında testler geçerse imaj GitHub kayıt deposuna (ghcr.io) gönderilir; ek anahtar gerekmez.\n"
            "- Kendi sunucuna kurmak için: `sunucuya dağıt: kullanici@sunucu` (SSH anahtarın tanımlı olmalı).\n\n`pipeline çalıştır` yazarsan aynı adımları bu bilgisayarda koşarım.")


def _docker(*args: str, timeout_s: float = 600) -> process_utils.ProcessResult:
    exe = shutil.which("docker")
    if not exe:
        raise OSError("Docker kurulu değil")
    return process_utils.run_process([exe, *args], timeout_s=timeout_s, max_output_chars=6000)


def _step(name: str, command: str, ok: bool, output: str = "") -> str:
    shown = "\n".join(output.strip().splitlines()[-6:])
    return f"{'✓' if ok else '✗'} **{name}** — `{command}`" + (f"\n```\n{shown[-900:]}\n```" if shown and not ok else "")


def run(ws_dir: Path, meta: dict) -> str:
    """The workflow's steps on this computer, each with its command and result."""
    import machine

    machine.ensure_docker()
    if not (ws_dir / ".github" / "workflows" / "ci.yml").is_file():
        write(ws_dir, meta)
    steps = plan(ws_dir, meta)
    lines = ["**Boru hattı bu bilgisayarda çalıştırıldı:**"]
    tag = f"cm6453-ci-{ws_dir.name.lower()}"
    with tempfile.TemporaryDirectory(prefix="cm6453_ci_", ignore_cleanup_errors=True) as tmp:
        stage = Path(tmp) / "ws"
        shutil.copytree(ws_dir, stage, ignore=shutil.ignore_patterns(".history", ".git", ".data", "data"))
        built = _docker("build", "-q", "-t", tag, str(stage))
        lines.append(_step("İmaj derleme", "docker build -t app:ci .", built.returncode == 0, built.stderr or built.stdout))
        if built.returncode != 0:
            return "\n\n".join([*lines, "**Sonuç: BAŞARISIZ** (imaj derlenemedi; internet ya da taban imaj eksik olabilir)."])
        try:
            if steps["kind"] == "service":
                passed, report = service_run.verify(ws_dir, service_run.LANGUAGES[meta["service"]["language"]])
                tally = next((line for line in report.splitlines() if line.startswith("SONUC")), report.splitlines()[0])
                lines.append(_step(f"Davranış testleri ({tally.replace('SONUC ', '')})", steps["test"], passed, report))
            elif steps["kind"] == "static":
                done = _docker("run", "--rm", "--network", "none", "-v", f"{stage.resolve()}:/app", "-w", "/app", steps["image"], "sh", "-c", f"{steps['build']} && {steps['test']}")
                passed = done.returncode == 0
                lines.append(_step("Sözdizimi denetimi", "node --check *.js", passed, done.stderr))
            else:
                command = f"{steps['start']} & sleep 4 && {steps['test']}" if steps["kind"] == "web" else steps["test"]
                done = _docker("run", "--rm", "--network", "none", tag, "sh", "-c", command, timeout_s=200)
                passed = done.returncode == 0
                lines.append(_step("Testler", steps["test"], passed, done.stdout + done.stderr))
        finally:
            _docker("rmi", "-f", tag, timeout_s=60)
    verdict = "**Sonuç: BAŞARILI** — GitHub'a gönderildiğinde aynı adımlar orada çalışır (yayın adımı yalnız GitHub'da)." if passed else "**Sonuç: BAŞARISIZ** — yukarıdaki çıktıya bak."
    return "\n\n".join([*lines, verdict])


def status(ws_dir: Path) -> str:
    """The latest runs of the real pipeline, or why there are none yet."""
    if not github_flow.remote(ws_dir):
        return ("**Henüz GitHub boru hattı yok: projenin bir deposu yok.** Önce `github deposu aç` ya da `github deposu: <adres>` ile depo bağla; "
                "ilk gönderimde `.github/workflows/ci.yml` çalışmaya başlar. Bu arada `pipeline çalıştır` ile aynı adımları burada deneyebilirsin.")
    exe = shutil.which("gh")
    if not exe or not github_flow.signed_in():
        return f"Sonuçları okuyamıyorum (GitHub CLI bağlı değil). Tarayıcıdan bak: {github_flow.remote(ws_dir).removesuffix('.git')}/actions"
    done = process_utils.run_process([exe, "run", "list", "--limit", "5"], cwd=ws_dir, timeout_s=40)
    if done.returncode != 0 and "404" in done.stderr + done.stdout:
        return f"**Boru hattı yok: {github_flow.remote(ws_dir)} adresinde bir depo bulunamadı.** Önce depoyu aç (`github deposu aç` ya da https://github.com/new), sonra `github'a at` yaz."
    if done.returncode != 0:
        return f"GitHub'dan okunamadı:\n```\n{(done.stderr or done.stdout)[-500:]}\n```"
    return f"```\n{done.stdout.strip() or 'Henüz çalışma yok.'}\n```"
