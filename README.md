# AXEL EVOLVE

**A self-evolving, multi-agent system that plans tasks, acquires skills, and
improves its responses from user feedback.**

AXEL EVOLVE uses locally hosted Ollama models to decompose user requests,
route subtasks to skill-specific agents, combine their work, and evaluate the
result. When a required skill is missing, it can create a reusable skill
document from fetched documentation and then generate an agent for it.

[Getting started](#getting-started) | [Model selection](#model-selection) | [API endpoints](#api-endpoints) | [Architecture diagram](#architecture)

## Features

- **Task decomposition:** Breaks a request into ordered subtasks and assigns a
  skill to each one.
- **Automatic agent creation:** Generates a reusable Python agent for each
  new skill and preserves existing modules.
- **Local model routing:** Uses installed coding and evaluation models when
  available. You can override the model for a single skill or an entire role.
- **Failure recovery:** Makes up to five attempts per candidate agent, then
  tries approved fallbacks. Independent steps can still finish if another fails.
- **Dynamic skill acquisition:** Makes up to three attempts to fetch
  documentation and create a `SKILL.md` for a missing skill.
- **Response synthesis and confidence evaluation:** Combines successful
  subtask results and evaluates the final response on a 0–100 scale.
- **Feedback-driven refinement:** For a low-confidence response (below 70), the
  user can reject it and provide improvement notes. AXEL EVOLVE saves reusable
  guidance to the involved skills and reruns the subtasks, up to five times.

## How It Works

1. The task analyzer reviews the request and available skills and agents.
2. Missing skills are acquired from documentation and added under `skills/`.
   On success, the corresponding agent is generated and the task is analyzed
   again.
3. Agents execute subtasks in dependency order. Successful results are retained
   if another subtask cannot be completed.
4. The response combiner produces a final answer and identifies incomplete
   subtasks.
5. The confidence evaluator scores the combined answer. If the score is below
   70, the user can accept it or provide feedback to refine the skills and rerun
   the agents.

### Agent creation and execution

Axel still creates a Python module for each new skill and skips existing files.
New agents and the bundled Python agent use `agents/runtime.py` to request
a structured status and answer. Invalid responses and reported failures trigger
retries. Existing custom agents may still return plain text. Axel checks for
common failure phrases, but cannot prove that an answer is correct or run
generated code. A failed prerequisite blocks its dependents. Independent work
continues and partial answers list the missing steps. The API caps confidence
below 70 for partial results even when the evaluator rates them higher.

For example, if a data import fails, Axel skips a chart that requires the
imported data. It can still finish an independent task such as drafting a
report outline. The final answer lists the incomplete step IDs.

### Model selection

Axel checks installed Ollama model names in the order shown below. Only
`llama3` is required for the default setup.

| Role | Automatic selection order |
| --- | --- |
| Python, JavaScript, TypeScript, SQL, Java, Rust, coding and programming agents | `qwen2.5-coder:latest` → `qwen2.5-coder:14b` → `llama3` |
| Confidence evaluator | `gemma2:9b` → `gemma2:latest` → `llama3` |
| Planning, synthesis, skill acquisition, refinement and other agents | `llama3` |

Selection checks installed names only. If a specialist is too large for
your machine, choose a smaller model explicitly.

Set environment variables before starting the CLI or API. The most specific
setting wins, followed by role, global default, then automatic selection.
Roles are PLANNER, AGENT, COMBINER, EVALUATOR, ACQUIRER and REFINER.
Skill names are uppercased with punctuation and spaces converted to underscores.

```powershell
$env:AXEL_MODEL = "llama3"
$env:AXEL_SKILL_PYTHON_MODEL = "qwen2.5-coder:14b"
$env:AXEL_EVALUATOR_MODEL = "gemma2:9b"
```

Setting only `AXEL_MODEL` disables automatic specialist selection.
Custom agents with their own model calls keep their existing behavior.

### Documentation sources

Skill acquisition asks Ollama to suggest direct HTTPS documentation URLs,
preferring primary or official references. The application rejects non-HTTPS
URLs and destinations that resolve to private or non-public IP addresses.
Fetched source URLs are included in the generated skill file. Sources are not
restricted to a domain allowlist, so review generated skills and their sources
before relying on them.

## Requirements

- Python 3.12 or later
- [Ollama](https://ollama.com/) installed and running
- The `llama3` model available in Ollama
- Internet access for acquiring missing skills

Pull the model before running the application:

```shell
ollama pull llama3
```

## Getting Started

Create and activate a virtual environment from the repository root:

```shell
uv venv
```

Windows PowerShell:

```powershell
.\.venv\Scripts\Activate.ps1
```

macOS or Linux:

```shell
source .venv/bin/activate
```

Install the project dependencies:

```shell
uv pip install -r requirements.txt
```

Start the API and Streamlit interface in separate terminals from the repository
root:

```shell
uvicorn api:app --reload
```

```shell
streamlit run app.py
```

Open the Streamlit URL shown in the terminal. The API listens on
`http://localhost:8000`; set `AXEL_API_URL` if the UI should use another API
address. Task state and execution history are stored in `data/tasks.sqlite3` by
default; set `AXEL_TASK_DB` to change the database path. Ollama must remain
available while the API analyzes tasks, runs agents, evaluates responses, or
acquires skills. The original CLI remains available with `python main.py`.

### API endpoints

- `POST /api/tasks` submits a task and returns immediately with its ID.
- `GET /api/tasks/{id}` returns task details and execution output.
- `GET /api/tasks/{id}/status` returns the current status and progress.
- `GET /api/agents` lists generated agents and their current availability.
- `GET /api/skills` lists acquired skills.
- `GET /api/history` lists previous tasks.
- `POST /api/tasks/{id}/feedback` applies feedback and queues a rerun.

## Running Tests

Install `pytest` in the active environment if it is not already available:

```shell
uv pip install pytest
python -m pytest
```

## Project Structure

```text
.
├── agents/
│   ├── generated/              # Skill-specific agent modules
│   ├── agentgenerator.py       # Creates agents for available skills
│   ├── agentrunner.py          # Loads and runs agents
│   ├── models.py               # Selects models by role and skill
│   ├── runtime.py              # Checks structured agent responses
│   ├── confidenceevaluator.py  # Scores agent responses
│   ├── responsecombiner.py     # Combines subtask results
│   └── taskanalyzer.py         # Decomposes and routes tasks
├── skills/
│   ├── python/
│   │   └── SKILL.md            # Example skill instructions
│   ├── skillacquirer.py        # Fetches docs and creates missing skills
│   ├── skillrefiner.py         # Turns feedback into reusable guidance
│   └── skillregister.py        # Lists, loads, and refines skills
├── tests/                      # Automated tests
├── api.py                      # FastAPI endpoints and background task workers
├── app.py                      # Streamlit user interface
├── main.py                     # CLI entry point and shared orchestration
├── requirements.txt
└── Dockerfile
```

Newly acquired skills are stored in their own directory under `skills/`, with
their source URLs recorded in `SKILL.md`. Generated agent modules are stored
under `agents/generated/`.

## Architecture
<img width="2850" height="3973" alt="Axel Evolve" src="https://github.com/user-attachments/assets/adcb6801-1fb9-4126-9d4d-015a73299dad" />

## Docker

The included `Dockerfile` runs the FastAPI backend on port 8000. Start the
Streamlit interface separately with `streamlit run app.py` and configure
`AXEL_API_URL` to reach the backend. Ollama and the `llama3` model are separate
dependencies and must be reachable from the API container at runtime.
