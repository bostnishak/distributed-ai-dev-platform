# Distributed AI Software Development Platform

CM6453 Software Engineering Process and DevOps (instructor: Ensar Gül), term project of **team6**.

A web platform in which a **master agent** reads a software requirements document, splits it into development tasks with dependencies, gives each task to the agent whose local LLM suits it, checks and reviews the results, and puts them together into a runnable application. Each team member runs one agent with a different open model in [Ollama](https://ollama.com); external cloud LLMs are off by default ([ADR-0001](docs/adr/0001-cloud-providers.md)). The web interface is in Turkish.

**Start here:** [final report (PDF)](docs/report/CM6453_team6_Report.pdf) · [demo video](docs/report/team6_demo.mp4) · [Trello board](https://trello.com/b/VvJnXmp6/devops-project-ai) · [Scrum records](docs/scrum/README.md) · [known limits](#known-limits)

## Where each requirement is shown

| Requirement | Where to look |
|---|---|
| Master decomposes the requirements into tasks | [`master/decompose.py`](master/decompose.py) (specification and task graph), [`master/doc_checks.py`](master/doc_checks.py) (checks the result against the document) |
| Master evaluates agent capabilities | [`master/model_exam.py`](master/model_exam.py), [`master/exam_api.py`](master/exam_api.py): graded tasks in five dimensions, started from the *Ajanlar* tab |
| Master distributes the tasks | [`master/selection.py`](master/selection.py), [`master/task_weights.py`](master/task_weights.py) (weighted choice with a recorded reason), [`master/tasks_api.py`](master/tasks_api.py) (agents pull tasks under a lease) |
| Master coordinates the work | [`master/scheduler.py`](master/scheduler.py) (dependencies), [`master/review_scheduler.py`](master/review_scheduler.py) (review and fix tasks), [`master/validation.py`](master/validation.py) (result checks), [`agent/`](agent/) (worker) |
| Master integrates the results | [`master/project_repo.py`](master/project_repo.py) (git commit per accepted result), [`master/project_merge.py`](master/project_merge.py), [`master/project_integrate.py`](master/project_integrate.py), [`master/project_tests.py`](master/project_tests.py) |
| Scrum, 5 sprints | [`docs/scrum/`](docs/scrum/README.md): [1](docs/scrum/sprint-1/), [2](docs/scrum/sprint-2/), [3](docs/scrum/sprint-3/), [4](docs/scrum/sprint-4/), [5](docs/scrum/sprint-5/) · [product backlog](docs/scrum/product-backlog.md) · [traceability](docs/scrum/traceability.md) |
| Trello board | <https://trello.com/b/VvJnXmp6/devops-project-ai> |
| GitHub process | [CONTRIBUTING.md](CONTRIBUTING.md), [`.github/workflows/ci.yml`](.github/workflows/ci.yml), the pull request history |
| Final report | [`docs/report/`](docs/report/) |

## Quick start

Requirements: Git, Python 3.12, [Ollama](https://ollama.com). Docker is needed to run generated code and tests in the isolated sandbox.

**Windows (PowerShell)**

```powershell
git clone https://github.com/bostnishak/distributed-ai-dev-platform.git
cd distributed-ai-dev-platform
python -m venv master\venv
.\master\venv\Scripts\python.exe -m pip install -r master\requirements.txt
Copy-Item .env.example .env
python scripts\setup_env.py          # fills in the empty secrets in .env
ollama pull qwen3.5:4b
ollama pull bge-m3                   # embeddings
.\scripts\dev.ps1
```

**Linux / macOS**

```bash
git clone https://github.com/bostnishak/distributed-ai-dev-platform.git
cd distributed-ai-dev-platform
cp .env.example .env
python3 scripts/setup_env.py
ollama pull qwen3.5:4b
ollama pull bge-m3
bash scripts/dev.sh                  # creates master/venv on first run
```

Open <http://127.0.0.1:8000> (health: `/health`, readiness: `/ready`, metrics: `/metrics`). With the master running, `.\scripts\demo_checklist.ps1` checks that it is ready for a demo.

**Agents.** Team members connect their computers with [agent-node/README.md](agent-node/README.md). While a member's agent is not connected, the master's computer stands in for it with the same model if that model is installed ([`master/local_standin.py`](master/local_standin.py); set `STANDIN=off` to disable).

**Docker Compose** (needs `.env` as above):

```bash
docker compose --profile core up -d --build                  # master
docker compose --profile core --profile agents up -d --build # master + the uye1 agent
docker compose --profile staging up -d --build               # master + agents uye1..uye6
docker compose --profile web-search up -d                    # local SearXNG search
docker compose --profile sandbox build                       # sandbox image
```

## Known limits

- **Open-question check (PB-60) is only partly met:** on the sample documents at least one remaining question is still answered by the document.
- **Small local models need small change requests:** the 7B coder model cannot apply a large change in one revision.
- **Daily burndown was recorded only for Sprint 1;** for Sprints 2–5 the report gives a burndown by sprint computed from estimates.
- **Live checks:** most ran on one computer. The team demonstrated task reassignment across computers, but the event logs are not attached.

Details are in the [final report](docs/report/CM6453_team6_Report.pdf).

## Team

| Name | Student no. | Role (assigned by the instructor) | Agent · Model |
|---|---|---|---|
| İshak Bostan | 2304010592 | Master agent's LLM (the master runs on this computer) | `uye1` · `qwen3.5:4b` (Alibaba) |
| Zeynep Duru Küçük | 2304010588 | Scrum Master · Trello, backend | `uye2` · `phi4-mini` (Microsoft) |
| Furkan Kaan Özbeyli | 2304010585 | Sub-agent interface | `uye3` · `llama3.2:3b` (Meta) |
| Semih Sarıca | 2304010590 | LLM model selection | `uye4` · `gemma4:e4b` (Google) |
| Işıl Karademir | 2304010607 | GitHub processes | `uye5` · `qwen2.5-coder:7b` (Alibaba) |
| Berfin Yiğit | 2304010589 | Web interface, dashboard | `uye6` · `qwen3:1.7b` (Alibaba) |

## Architecture

```text
Browser (Turkish web interface)
   | HTTP + server-sent events
Master (FastAPI, 127.0.0.1:8000 or the Tailscale address)
   |- task decomposition, agent selection, review, integration
   |- in-process LLM gateway -> local Ollama
   |- SQLite with versioned migrations
   +- Docker sandbox (no network, non-root)
   ^ agents pull tasks (token auth, over Tailscale)
Agents (one per member) -> Ollama on the member's own computer
```

Details: [docs/architecture.md](docs/architecture.md) · [docs/SRS.md](docs/SRS.md) · [docs/adr/](docs/adr/)

## Beyond the assignment

The same master also contains a chat assistant, retrieval with citations and answer checks (`master/rag/`, `master/hallucination/`), document, slide and data studios (`master/studios/`), a code generation pipeline (`master/factory/`) and login, roles and encrypted backups. These are extras; the table above is the assignment.

## Tests and CI gates

Install the development dependencies first: `.\master\venv\Scripts\python.exe -m pip install -r master\requirements-dev.txt`

```powershell
.\master\venv\Scripts\python.exe -m ruff check master agent scripts
.\master\venv\Scripts\python.exe -m pytest master/tests/ -q                 # full suite, takes a long time
.\master\venv\Scripts\python.exe -m pytest -m security master/tests/ -v
.\master\venv\Scripts\python.exe scripts/plan_tool.py check
.\master\venv\Scripts\python.exe scripts/plan_tool.py wiring --fail-on-new
.\master\venv\Scripts\python.exe scripts/quality_gate.py
.\master\venv\Scripts\python.exe eval/run.py --limit 50                    # offline grounding eval
```

## Repository layout

| Path | Contents |
|---|---|
| `master/` | FastAPI master, web interface (`static/`), migrations, tests |
| `agent/` | Agent service run on each member's computer, with tests |
| `agent-node/` | Setup and start scripts for members (Windows, macOS, Linux) |
| `docker/` | Sandbox and search service files |
| `eval/` | Golden, red-team and retrieval sets (650 samples) and the eval runner |
| `frontend/` | TypeScript `checkJs` and Playwright tooling for the interface |
| `scripts/` | Launchers, CI gates, benchmarks and report generators |
| `docs/` | Report, Scrum records, architecture, ADRs, runbooks, planning notes (partly in Turkish) |

More: [user guide](docs/user-guide.md) · [runbooks](docs/runbooks/README.md) · [plan and evidence-based progress](docs/plan-v2/README.md) · [CHANGELOG.md](CHANGELOG.md)
