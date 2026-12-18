# HealCI — Self-Healing CI/CD & Log Triage Agent

**HealCI** is an autonomous CI/CD failure triage and remediation agent. When a build or test suite fails, HealCI parses the stack traceback, loads only the implicated repository files, checks episodic SQLite memory for known fixes, generates a deterministic patch using Google Gemini structured outputs, verifies the fix inside an isolated `pytest` sandbox, and queues a GitHub Pull Request behind a **Human-in-the-Loop approval gate**.

![HealCI](C:\Users\Naga Venkatesh\OneDrive\Pictures\Screenshots\HealCI.png)

## Why HealCI?

* **Manual triage is slow:** Routine CI breakages typically cost developers 20–30 minutes of context switching and log digging.

* **Plain LLM chatbots guess blindly:** They suggest fixes without executing the repository's test suite.

* **Naive auto-fixers break trust:** Raw LLM unified diffs often fail to apply, unbounded retry loops burn tokens, and unreviewed auto-commits put production at risk.

HealCI solves all three by combining **bounded reasoning**, **deterministic `difflib` patches**, **sandbox test proof**, **zero-LLM incident memory**, and **human PR approval**.

## Key Features

* **6-Stage LangGraph Pipeline:** `parse_log` -> `locate_code` -> `check_memory` -> `generate_patch` -> `verify_test` -> `open_pr` with a hard `max_retries=2` (max 3 attempts) circuit breaker.

* **Real-Time SSE Streaming Trace (`POST /triage/stream`):** Streams every LangGraph node transition live to the UI as a horizontal pipeline stepper.

* **Past Incident Memory ("Fix Once, Heal Instantly"):** Stores verified fixes in SQLite (`incident_memory.db`). Exact repeat failures replay with **0 LLM calls** (still re-verified in the sandbox); drifted code falls back to Gemini with similar-incident RAG hints.

* **Multi-Model Gemini Resilience:** Automatic failover across free-tier Gemini models (`gemini-3.8-flash` -> `gemini-3.6-flash` -> `gemini-3.1-flash-lite`) with exponential backoff, jitter, and 60s timeout for `429/500/502/503/504` resilience.

* **Deterministic Diffs & Isolated Sandbox:** Generates complete patched source via Pydantic v2 structured output (`LLMPatchDecision`), computes clean diffs via Python `difflib.unified_diff`, and runs `pytest` inside an ephemeral `tempfile.TemporaryDirectory` with isolated `PYTHONPATH`, path-traversal protection, and a 20s subprocess timeout.

* **Dark-Mode DevOps Console:** Streamlit console featuring **Triage & Patch Studio** (GitHub-style color diff viewer + one-click Approve PR), **Sandbox Execution Logs**, and **Incident Memory** management.

* **Offline-Safe Demo Mode:** Opens real GitHub PRs via `PyGithub` when `GITHUB_TOKEN` is configured, or falls back cleanly to a dry-run preview without tokens.

## Architecture

```
flowchart LR
    A["CI Failure Log"] --> B["parse_log (<= 5 files)"]
    B --> C["locate_code (Line Numbers)"]
    C --> D["check_memory (SQLite)"]
    D -->|Exact Match| F["verify_test (Isolated pytest)"]
    D -->|Miss / Drift + RAG Hints| E["generate_patch (Gemini + difflib)"]
    E --> F
    F -->|Fail & retries <= 2| E
    F -->|Pass| G["Human Diff Review"]
    G -->|Approve| H["open_pr (PyGithub / Dry-Run)"]
    F -->|Pass| I["Save to incident_memory.db"]


```

## Tech Stack

| Layer | Technologies | 
| ----- | ----- | 
| **Agent Orchestration** | Python 3.10+, LangGraph (`StateGraph`, `stream_mode="updates"`), Pydantic v2 | 
| **LLM & Resilience** | `google-genai` SDK (`gemini-3.8-flash`, `gemini-3.6-flash`, `gemini-3.1-flash-lite`), exponential backoff + jitter | 
| **Backend & Streaming** | FastAPI, Uvicorn, Server-Sent Events (SSE) | 
| **Verification & Diffing** | `difflib.unified_diff`, `pytest`, `tempfile.TemporaryDirectory`, subprocess 20s timeout | 
| **Memory & Integrations** | SQLite (`incident_memory.db`), `PyGithub`, GitHub Actions (`.github/workflows/self-healing-ci.yml`) | 
| **Frontend & Packaging** | Streamlit (dark-mode DevOps console), Docker & Docker Compose | 

## Project Structure

```
self-healing-ci/
├── app/
│   ├── agent/
│   │   ├── graph.py          # 6-stage LangGraph workflow + Gemini multi-model resilience
│   │   ├── memory.py         # SQLite Past Incident Memory (exact replay + RAG hints)
│   │   ├── prompts.py        # System & retry prompt builders
│   │   └── tools.py          # Traceback parser, file reader, line stripper, difflib builder
│   ├── sandbox/
│   │   └── github_client.py  # PyGithub PR automation + offline dry-run fallback
│   │   └── runner.py         # Isolated temp-dir pytest runner with path & timeout guards
│   ├── ui/
│   │   └── dashboard.py      # Dark-mode HealCI Streamlit console (SSE stepper + diff studio)
│   ├── main.py               # FastAPI server (/health, /triage, /triage/stream, /memory)
│   └── schemas.py            # Pydantic v2 request/response and AgentStep models
├── demo_repo/
│   ├── models.py             # OrderItem schema
│   ├── billing.py            # Billing logic with 3 planted demo bugs
│   ├── tests/
│   │   └── test_billing.py   # Pytest suite reproducing all 3 bug classes
│   └──
├── .github/workflows/
│   └── self-healing-ci.yml   # GitHub Actions CI webhook integration
├── .env.example              # Environment variable template (never commit real .env)
├── .gitignore
├── requirements.txt
└── README.md


```

## Quickstart (Local Setup)

### 1. Clone the Repository

```
git clone https://github.com/25A35A0513/HealCI.git
cd HealCI


```

### 2. Create a Virtual Environment & Install Dependencies

**Windows (PowerShell / CMD):**

```
python -m venv .venv
.venv\Scripts\activate
pip install -r requirements.txt


```

**macOS / Linux:**

```
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt


```

### 3. Configure Environment Variables

Create a `.env` file in the project root (do **not** commit this file):

```
GEMINI_API_KEY=your_gemini_api_key_here
GEMINI_MODEL=gemini-3.8-flash
GEMINI_FALLBACK_MODELS=gemini-3.6-flash,gemini-3.1-flash-lite
LLM_RETRY_ROUNDS=3
LLM_RETRY_BASE_DELAY=3

# Optional: leave blank to use offline dry-run PR mode
GITHUB_TOKEN=
GITHUB_REPO=


```

### 4. Verify the Demo Suite Fails as Expected

```
python -m pytest demo_repo/tests


```

### 5. Run the Backend & DevOps Console

Open two terminals (with `.venv` activated in both):

**Terminal 1 — FastAPI Backend:**

```
uvicorn app.main:app --reload --port 8000


```

**Terminal 2 — HealCI Streamlit Console:**

```
streamlit run app/ui/dashboard.py


```

Open `http://localhost:8501` in your browser.

## API Endpoints

| Method | Endpoint | Description | 
| ----- | ----- | ----- | 
| `GET` | `/health` | Service health check | 
| `POST` | `/triage` | Run synchronous self-healing triage and return full trace + diff | 
| `POST` | `/triage/stream` | Stream real-time LangGraph stage updates via Server-Sent Events (SSE) | 
| `POST` | `/runs/{run_id}/approve-pr` | Approve a sandbox-verified patch and open a GitHub PR (or dry-run) | 
| `GET` | `/memory` | List stored verified incident fixes in SQLite | 
| `DELETE` | `/memory` | Clear stored incident memory entries | 

## Live Demo Scenarios (`demo_repo/`)

HealCI ships with a billing microservice containing **3 planted failure classes**:

1. **`ZeroDivisionError`** — Empty cart edge case in `calculate_average_item_price` (`demo_repo/billing.py`).

2. **`KeyError`** — Unhandled expired/unknown discount code (`'EXPIRED99'`) in `apply_discount` (`demo_repo/billing.py`).

3. **`AttributeError`** — Cross-file schema mismatch (`item.price` vs. `item.unit_price` in `OrderItem` across `demo_repo/models.py` and `demo_repo/billing.py`).

Run any scenario once to watch Gemini diagnose and verify the patch in real time, then re-run the same failure to see **Past Incident Memory** heal it in `< 1s` with **0 LLM calls**.

## Safety Guardrails & Production Roadmap

**Built-In Guardrails:**

* Bounded prompt context (`<= 5` traceback files)

* Path-traversal protection (`sandbox_repo in patch_target.parents`)

* 20-second sandbox subprocess timeout & isolated `PYTHONPATH`

* Hard `max_retries=2` (3 attempts) cost circuit breaker

* 100% Human-in-the-Loop PR approval gate

**Next Steps for Production:**

* Upgrade ephemeral temp sandboxes to isolated Docker / Firecracker microVMs

* Native GitHub App webhook listener for failed CI check suites

* Secret redaction before LLM calls, RBAC, and zero-data-retention model endpoints

* Slack / PR comment approvals and multi-language test runners (Node, Go, Java)

## Team

* **Agent Core:** Traceback parser, LangGraph state machine, Gemini structured outputs & Incident Memory

* **Sandbox & Infra:** Isolated `pytest` runner, FastAPI + SSE backend, `PyGithub` PR automation

* **UI & Demo Suite:** Dark-mode HealCI Streamlit console & `demo_repo/` billing test suite
