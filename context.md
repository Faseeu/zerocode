# ZeroCode — full project context for LLM planning

> Source snapshot: branch `arena/9f29762a-zerocode`; HEAD `ded094b0cd931116ad62bf74b9beb710bd1675a5`.
> This file includes all project Python source and tests, project docs, and hand-maintained configuration in the **Project files** appendix. Binary images and the generated `uv.lock` are omitted; dependency requirements are in `pyproject.toml`.

## Planning brief

Use this file as the working context for proposing a plan for ZeroCode. First inspect the current implementation described and included below; distinguish confirmed behavior from assumptions. Make a phased plan with paths, dependencies, tests, migration risks, and acceptance criteria. Do not suggest replacing core DSA functionality or silently reducing user-facing capabilities.

## Product summary

ZeroCode combines two related but distinct pieces: (1) a hand-built DSA/reliability gateway for LLM requests, exposed by a CLI; and (2) an Agno coding agent in a Streamlit app with a workspace IDE. Streamlit's agent calls Agno and its configured model directly; it does **not** currently route through the DSA gateway.

The Streamlit app offers an Agent tab with model selection, chat, and tool approval, plus a Workspace IDE tab for browsing, editing, diff preview, saving, running Python, creating files, and undoing changes. The gateway CLI supports cache, provider ranking, quotas, circuit breaking, a request queue, and telemetry.

## Established design choices and constraints

- Keep both heaps: provider-ranking heap and priority request queue.
- Preserve the DSA core, including the custom LRU implementation; do not replace it with `functools.lru_cache` where the project cache is relevant.
- Provider/model selection uses a configured default and a Streamlit dropdown override; only models with configured API keys are offered.
- Agno is the agent orchestration layer. Use its built-in `Workspace` for scoped read/list/search; ZeroCode keeps explicit control over write/edit/undo/run actions, validation, and approvals.
- Guarded agent tool operations (write, edit, Python run, undo) need user approval through Agno HITL. Resolve all active requirements before continuing a paused run.
- The Workspace IDE is native Streamlit; retain editor, diff, save, run/output, create-file, and undo functionality.
- Python execution is subprocess-based and timeout-limited, not a security sandbox. Do not describe it as safe for untrusted code.
- Simplify obsolete layers and control flow, not product capability or core data structures.

## Runtime paths

### Streamlit / Agno agent

1. Streamlit loads available models from `model_config.py` and chooses the environment-configured default unless the user changes the dropdown.
2. `create_agent()` constructs an Agno `Agent` with model, instructions, built-in Workspace inspection tools, and controlled ZeroCode tools.
3. `agent.run()` returns a `RunOutput`; Agno carries model/tool interactions. Tool outputs go back into the agent loop until a final response is returned.
4. Confirmation-required operations pause the run. Streamlit displays the tool name and arguments; the user approves or rejects each active requirement; then the UI continues the run.
5. Workspace IDE actions use the same ZeroCode `Workspace` validation/history for manual writes and a 10-second subprocess runner for Python execution.

### CLI / DSA gateway

1. `zerocode <prompt>` calls `build_gateway()` and submits an `LLMRequest` directly through `Gateway.complete()`.
2. `Router.route()` checks the response cache; on a miss, estimates token use and asks the provider selector to rank eligible providers by quota headroom while excluding blocked/cooling-down providers.
3. The router calls providers in rank order, records rate limits/failures or success, updates quota and breaker state, caches successes, and emits telemetry. It raises `AllProvidersFailed` if all candidates fail.
4. `Gateway.submit()`/`run_next()` is an optional separate priority-queue path; direct `complete()` routes immediately.

## DSA and core algorithms

| Component | Implementation | Role / notes |
|---|---|---|
| Doubly linked list | `src/zerocode/core/doubly_linked_list.py` | O(1) operations underpin LRU recency and workspace timeline snapshots. |
| LRU map | `src/zerocode/core/lru_map.py` | Custom bounded map/list LRU; used by gateway response cache. |
| Response cache | `src/zerocode/gateway/response_cache.py` | Cache key is whitespace-normalized prompt and `max_tokens`; cache hits are marked in response. |
| Provider-ranking heap | `src/zerocode/gateway/provider_selector.py` | `heapq` max-headroom ordering (negative ratio), chain order as tie-break, filters quota and breaker eligibility. |
| Priority request queue | `src/zerocode/gateway/request_queue.py` | `heapq` ordered by request priority with monotonic insertion counter for stable ties. |
| Quota windows | `src/zerocode/gateway/quota_tracker.py` | Request/token sliding windows, cooldowns, headroom calculations. |
| Circuit breaker | `src/zerocode/gateway/circuit_breaker.py` | Closed/open/half-open states with failure threshold and recovery timeout. |
| Token estimate | `src/zerocode/gateway/token_estimator.py` | Rough heuristic: max(1, chars // 4) plus requested max tokens. |
| Telemetry | `src/zerocode/gateway/telemetry.py` | Bounded event deque plus cumulative counts; nearest-rank percentile helper. |
| FNV-1a | `src/zerocode/core/fnv_hash.py` | DSA learning/example implementation, covered by tests. |

## Workspace behavior and limits

- Workspace root is resolved and created on initialization. Relative paths are resolved (including symlinks/`..`) and rejected if outside the root.
- File listing omits hidden paths and `__pycache__`, sorts paths, and caps output to 200 items.
- Reads return text with replacement for undecodable bytes; reads require existing files.
- Writes enforce a 100,000-byte maximum and compile `.py` content before writing.
- A per-file `Timeline` starts with the prior contents (or empty content), snapshots each successful write, supports undo and redo in its data structure. `Workspace.undo()` restores a previous snapshot.
- Agent inspection is through Agno's local `Workspace` toolkit rooted at the project workspace, with only `read`, `list`, and `search` enabled and read size/line limits. Its tool name is simply `Workspace` in Agno; in code the project's own class is locally aliased as `ProjectWorkspace`.
- Custom ZeroCode tools return error strings on workspace errors. Python runner launches `[sys.executable, script]`, captures stdout/stderr, times out after 10 seconds by default, and keeps only the final 3,000 characters.
- The subprocess runner is **not** an OS/container sandbox; code can exercise the Python process's host permissions. The gateway `Router` is also not currently wired into the Streamlit agent.

## Model configuration and environment

- `GROQ_API_KEY` enables Groq Qwen and Groq GPT-OSS options; `OPENAI_API_KEY` enables OpenAI GPT-4.1 mini.
- `ZEROCODE_MODEL` selects the default model by catalog key (currently `groq-qwen`, `groq-gpt-oss`, or `openai-mini`); otherwise the first available option is used.
- `ZEROCODE_WORKSPACE` sets the Streamlit workspace root; default is `workspace` under the launch directory.
- The CLI gateway bootstrap currently requires `GROQ_API_KEY` and uses placeholder provider quota limits.
- Main dependencies are Agno with Groq extras, OpenAI SDK, and Streamlit. Development dependencies include pytest; optional `docs` group includes Matplotlib to regenerate PNG architecture diagrams.

## Commands

```bash
uv sync
export GROQ_API_KEY=your-key
# Optional provider
export OPENAI_API_KEY=your-key
uv run pytest -q
uv run streamlit run src/zerocode/ui/chat.py
uv run zerocode "Explain an LRU cache in one line"
# Optional: regenerate architecture PNGs
uv sync --group docs
uv run python scripts/generate_diagrams.py
# Regenerate this handoff file
uv run python scripts/build_context.py
```

## Tests and current evidence

Tests are organized by adapters, agent/workspace, DSA core, and gateway behavior. The codebase includes tests for workspace path confinement, validation/history, agent tools/approvals, model availability, LRU behavior, heap ordering, quotas, breakers, and cache/token estimation. Refer to the current test source in the appendix and run the suite before relying on any plan. Historical recent verification included a 55-test pass before the latest Matplotlib diagram change; the diagram change itself was validated by repeated deterministic PNG regeneration and `git diff --check`.

## Repository map

| Path | Purpose |
|---|---|
| `src/zerocode/ui/chat.py` | Streamlit Agent and Workspace IDE tabs, session state, approvals. |
| `src/zerocode/agent/agent.py` | Agno agent, built-in Workspace inspection toolkit, guarded project tool functions. |
| `src/zerocode/agent/workspace.py` | Root confinement, listing/read/write validation, snapshots/undo. |
| `src/zerocode/agent/timeline.py` | Doubly-linked-list-backed snapshot timeline. |
| `src/zerocode/agent/sandbox.py` | Timeout-based Python subprocess runner (not a security sandbox). |
| `src/zerocode/model_config.py` | Central provider/model catalog and factory. |
| `src/zerocode/gateway/` | Router, provider selection, cache, quotas, breaker, queue, telemetry, token estimate. |
| `src/zerocode/core/` | Custom linked list, LRU map, FNV hash. |
| `src/zerocode/contracts/` | LLM request/response, provider protocol, clocks, typed errors. |
| `src/zerocode/adapters/` | Groq provider adapter and chaos/failure mock. |
| `tests/` | Unit and integration-oriented tests by subsystem. |
| `scripts/generate_diagrams.py` | Matplotlib renderer for the four PNG architecture diagrams. |
| `scripts/build_context.py` | Generator for this self-contained context document. |
| `docs/architecture.md`, `docs/diagrams/` | Architecture explanation and generated PNG diagrams. |

## Generated and binary assets (not inlined)

The raster assets `artifacts/request-flow.png` and `docs/diagrams/{system-overview,request-lifecycle,workspace-safety,gateway-flow}.png` are not inlined; their generation logic is included in `scripts/generate_diagrams.py`. The generated dependency resolution file `uv.lock` is also not copied into this handoff; the direct dependency declarations are included from `pyproject.toml`.

## Complete project text files (source, tests, docs, and config)

Each following fenced section is the complete text content from the corresponding project file at this snapshot. This includes all Python application code and tests, docs, scripts, and hand-maintained package configuration. The generated dependency lockfile is intentionally omitted to keep the handoff focused and within practical LLM context limits; dependency ranges are in `pyproject.toml`.

### `.gitignore`

````text
# Python-generated files
__pycache__/
*.py[oc]
build/
dist/
wheels/
*.egg-info

# Virtual environments
.venv
.env
.pytest_cache/


workspace/
````

### `.python-version`

````text
3.13
````

### `README.md`

````markdown
# ZeroCode

A small DSA reliability gateway plus an Agno coding agent with a Streamlit UI.

## What it does
- **DSA gateway:** response caching, provider ranking, quota tracking, circuit breaking, and priority scheduling.
- **Agno coding agent:** uses Agno's built-in Workspace for scoped file reads, listing, and search; writes/edits require approval. Project-specific validation, undo history, and the timeout-limited Python runner are retained.
- **Provider selection:** choose a configured provider/model in Streamlit. Add another model in `src/zerocode/model_config.py`; available choices appear when their API key is set.
- **Streamlit UI:** chat with the agent or open the Workspace IDE tab to browse, edit, diff, save, run, and undo workspace files. Manual saves/runs are explicit user actions; agent write/edit/run/undo tools request approval.

The agent uses Agno's model and tool-calling interfaces instead of a hand-written prompt parser and custom tool-call loop. Streamlit reruns the script on every interaction, so the agent and workspace are held in `st.cache_resource`.

## Run it
Install the project and set at least one model provider key:

```bash
uv sync
export GROQ_API_KEY="your-groq-key"
# Optional, to enable the OpenAI choice too:
export OPENAI_API_KEY="your-openai-key"
uv run pytest -q
uv run streamlit run src/zerocode/ui/chat.py
```

Streamlit prints the local URL, usually `http://localhost:8501`. The model selector only shows providers whose API keys are set. `ZEROCODE_MODEL` can select the initial model by its key from `model_config.py`.

The gateway can also be tried from the command line with Groq:

```bash
uv run zerocode "Explain an LRU cache in one line"
```

## DSA structures
| Structure | File | Role |
|---|---|---|
| Doubly linked list | `core/doubly_linked_list.py` | LRU order and workspace undo history |
| LRU map | `core/lru_map.py` | Bounded response cache |
| Sliding window | `gateway/quota_tracker.py` | Request/token quota accounting |
| Priority heap | `gateway/request_queue.py` | Urgent-first request scheduling |
| Provider-ranking heap | `gateway/provider_selector.py` | Rank available providers by remaining quota |
| Ring buffer | `gateway/telemetry.py` | Bounded gateway event log |
| FNV-1a hash | `core/fnv_hash.py` | Implemented and tested DSA example |

## Architecture diagrams
See [`docs/architecture.md`](docs/architecture.md) for generated PNG diagrams of the system, request lifecycle, workspace safety, and DSA gateway. Install Matplotlib and regenerate them with:

```bash
uv sync --group docs
uv run python scripts/generate_diagrams.py
```

## Project layout
- `core/` and `gateway/`: the hand-built DSA/reliability component.
- `agent/`: Agno setup, workspace boundary, undo history, and Python runner.
- `model_config.py`: one small model catalog for the UI and agent.
- `ui/chat.py`: Streamlit interface.

## Limits
- The Python runner has a timeout but is **not a security sandbox**. Do not run untrusted code.
- Provider limits in the gateway are placeholders.
- The agent needs a configured model provider and internet access to make model calls.
````

### `docs/architecture.md`

````markdown
# ZeroCode architecture

These raster diagrams are generated from the checked-in Python source at [`scripts/generate_diagrams.py`](../scripts/generate_diagrams.py) using Matplotlib. They are deliberately rendered as PNG images (not SVG) for direct viewing in editors and documentation. Install the optional docs dependency and regenerate them with:

```bash
uv sync --group docs
uv run python scripts/generate_diagrams.py
```

Regeneration overwrites the four PNG files below. The diagrams describe implemented paths, not proposed behavior.

## System map

The Streamlit Agent tab calls Agno directly using the selected model. The CLI's DSA gateway is a separate path; it is not currently underneath Streamlit's agent chat.

![ZeroCode system map](diagrams/system-overview.png)

## Agent request lifecycle

Agno owns the model/tool-call loop. Streamlit owns the user-facing run state and approval controls. When a run pauses, all active requirements must be resolved before `continue_run`; tool results are fed back into the agent until it returns a final response.

![Agent request lifecycle](diagrams/request-lifecycle.png)

## Workspace safety and execution

Agno's built-in `Workspace` toolkit exposes root-scoped inspection operations only. ZeroCode functions retain control over mutations, validation, and undo history. Python execution is timeout-limited but is **not** a security sandbox.

![Workspace safety and undo](diagrams/workspace-safety.png)

## DSA gateway path

The command-line gateway uses ZeroCode's DSA structures: a custom LRU cache backed by a doubly linked list, a priority request heap, and a provider-ranking heap. Quota tracking, circuit breaking, adapters, and telemetry participate in routing.

![DSA gateway request flow](diagrams/gateway-flow.png)
````

### `pyproject.toml`

````toml
[project]
name = "zerocode"
version = "0.1.0"
description = "Add your description here"
readme = "README.md"
authors = [
    { name = "Faseeu", email = "faseuu92@gmail.com" }
]
requires-python = ">=3.13"
dependencies = [
    "agno[groq]>=3.3.3",
    "openai>=3.68.0",
    "streamlit>=1.68.0",
]

[project.scripts]
zerocode = "zerocode:main"

[build-system]
requires = ["uv_build>=0.11.21,<0.12.0"]
build-backend = "uv_build"

[dependency-groups]
dev = [
    "pytest>=9.2.0",
]
docs = [
    "matplotlib>=3.9,<4",
]

[tool.pytest.ini_options]
pythonpath = ["src"]
testpaths = ["tests"]
````

### `scripts/build_context.py`

````python
#!/usr/bin/env python3
"""Build a self-contained Markdown handoff with project context and source code."""

from __future__ import annotations

import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
OUTPUT = ROOT / "context.md"
TEXT_SUFFIXES = {
    ".py", ".toml", ".md", ".ini", ".cfg", ".yaml", ".yml",
    ".json", ".txt", ".sh", ".sql",
}
SPECIAL_TEXT_FILES = {".gitignore", ".python-version", "Dockerfile", "Makefile"}
EXCLUDED_PREFIXES = (".git/", ".venv/", "build/", "dist/", "node_modules/")


def included(path: str) -> bool:
    if path == OUTPUT.relative_to(ROOT).as_posix() or path.startswith(EXCLUDED_PREFIXES):
        return False
    item = Path(path)
    if path.startswith("artifacts/") or "__pycache__" in item.parts:
        return False
    return item.name in SPECIAL_TEXT_FILES or item.suffix.lower() in TEXT_SUFFIXES


def tracked_text_files() -> list[Path]:
    result = subprocess.run(
        ["git", "ls-files", "--cached", "--others", "--exclude-standard", "-z"],
        cwd=ROOT,
        check=True,
        capture_output=True,
    )
    paths = [p.decode("utf-8") for p in result.stdout.split(b"\0") if p]
    return sorted((ROOT / p for p in paths if included(p)), key=lambda p: p.relative_to(ROOT).as_posix())


def code_language(path: Path) -> str:
    suffix = path.suffix.lower()
    return {
        ".py": "python",
        ".toml": "toml",
        ".lock": "toml",
        ".md": "markdown",
        ".json": "json",
        ".yaml": "yaml",
        ".yml": "yaml",
        ".sh": "bash",
        ".sql": "sql",
        ".ini": "ini",
        ".cfg": "ini",
    }.get(suffix, "text")


def make_context() -> str:
    branch = subprocess.run(
        ["git", "branch", "--show-current"], cwd=ROOT, check=True,
        capture_output=True, text=True,
    ).stdout.strip()
    revision = subprocess.run(
        ["git", "rev-parse", "HEAD"], cwd=ROOT, check=True,
        capture_output=True, text=True,
    ).stdout.strip()
    files = tracked_text_files()
    sections = [
        "# ZeroCode — full project context for LLM planning",
        "",
        f"> Source snapshot: branch `{branch or '(detached)'}`; HEAD `{revision}`.",
        "> This file includes all project Python source and tests, project docs, and hand-maintained configuration in the **Project files** appendix. Binary images and the generated `uv.lock` are omitted; dependency requirements are in `pyproject.toml`.",
        "",
        "## Planning brief",
        "",
        "Use this file as the working context for proposing a plan for ZeroCode. First inspect the current implementation described and included below; distinguish confirmed behavior from assumptions. Make a phased plan with paths, dependencies, tests, migration risks, and acceptance criteria. Do not suggest replacing core DSA functionality or silently reducing user-facing capabilities.",
        "",
        "## Product summary",
        "",
        "ZeroCode combines two related but distinct pieces: (1) a hand-built DSA/reliability gateway for LLM requests, exposed by a CLI; and (2) an Agno coding agent in a Streamlit app with a workspace IDE. Streamlit's agent calls Agno and its configured model directly; it does **not** currently route through the DSA gateway.",
        "",
        "The Streamlit app offers an Agent tab with model selection, chat, and tool approval, plus a Workspace IDE tab for browsing, editing, diff preview, saving, running Python, creating files, and undoing changes. The gateway CLI supports cache, provider ranking, quotas, circuit breaking, a request queue, and telemetry.",
        "",
        "## Established design choices and constraints",
        "",
        "- Keep both heaps: provider-ranking heap and priority request queue.",
        "- Preserve the DSA core, including the custom LRU implementation; do not replace it with `functools.lru_cache` where the project cache is relevant.",
        "- Provider/model selection uses a configured default and a Streamlit dropdown override; only models with configured API keys are offered.",
        "- Agno is the agent orchestration layer. Use its built-in `Workspace` for scoped read/list/search; ZeroCode keeps explicit control over write/edit/undo/run actions, validation, and approvals.",
        "- Guarded agent tool operations (write, edit, Python run, undo) need user approval through Agno HITL. Resolve all active requirements before continuing a paused run.",
        "- The Workspace IDE is native Streamlit; retain editor, diff, save, run/output, create-file, and undo functionality.",
        "- Python execution is subprocess-based and timeout-limited, not a security sandbox. Do not describe it as safe for untrusted code.",
        "- Simplify obsolete layers and control flow, not product capability or core data structures.",
        "",
        "## Runtime paths",
        "",
        "### Streamlit / Agno agent",
        "",
        "1. Streamlit loads available models from `model_config.py` and chooses the environment-configured default unless the user changes the dropdown.",
        "2. `create_agent()` constructs an Agno `Agent` with model, instructions, built-in Workspace inspection tools, and controlled ZeroCode tools.",
        "3. `agent.run()` returns a `RunOutput`; Agno carries model/tool interactions. Tool outputs go back into the agent loop until a final response is returned.",
        "4. Confirmation-required operations pause the run. Streamlit displays the tool name and arguments; the user approves or rejects each active requirement; then the UI continues the run.",
        "5. Workspace IDE actions use the same ZeroCode `Workspace` validation/history for manual writes and a 10-second subprocess runner for Python execution.",
        "",
        "### CLI / DSA gateway",
        "",
        "1. `zerocode <prompt>` calls `build_gateway()` and submits an `LLMRequest` directly through `Gateway.complete()`.",
        "2. `Router.route()` checks the response cache; on a miss, estimates token use and asks the provider selector to rank eligible providers by quota headroom while excluding blocked/cooling-down providers.",
        "3. The router calls providers in rank order, records rate limits/failures or success, updates quota and breaker state, caches successes, and emits telemetry. It raises `AllProvidersFailed` if all candidates fail.",
        "4. `Gateway.submit()`/`run_next()` is an optional separate priority-queue path; direct `complete()` routes immediately.",
        "",
        "## DSA and core algorithms",
        "",
        "| Component | Implementation | Role / notes |",
        "|---|---|---|",
        "| Doubly linked list | `src/zerocode/core/doubly_linked_list.py` | O(1) operations underpin LRU recency and workspace timeline snapshots. |",
        "| LRU map | `src/zerocode/core/lru_map.py` | Custom bounded map/list LRU; used by gateway response cache. |",
        "| Response cache | `src/zerocode/gateway/response_cache.py` | Cache key is whitespace-normalized prompt and `max_tokens`; cache hits are marked in response. |",
        "| Provider-ranking heap | `src/zerocode/gateway/provider_selector.py` | `heapq` max-headroom ordering (negative ratio), chain order as tie-break, filters quota and breaker eligibility. |",
        "| Priority request queue | `src/zerocode/gateway/request_queue.py` | `heapq` ordered by request priority with monotonic insertion counter for stable ties. |",
        "| Quota windows | `src/zerocode/gateway/quota_tracker.py` | Request/token sliding windows, cooldowns, headroom calculations. |",
        "| Circuit breaker | `src/zerocode/gateway/circuit_breaker.py` | Closed/open/half-open states with failure threshold and recovery timeout. |",
        "| Token estimate | `src/zerocode/gateway/token_estimator.py` | Rough heuristic: max(1, chars // 4) plus requested max tokens. |",
        "| Telemetry | `src/zerocode/gateway/telemetry.py` | Bounded event deque plus cumulative counts; nearest-rank percentile helper. |",
        "| FNV-1a | `src/zerocode/core/fnv_hash.py` | DSA learning/example implementation, covered by tests. |",
        "",
        "## Workspace behavior and limits",
        "",
        "- Workspace root is resolved and created on initialization. Relative paths are resolved (including symlinks/`..`) and rejected if outside the root.",
        "- File listing omits hidden paths and `__pycache__`, sorts paths, and caps output to 200 items.",
        "- Reads return text with replacement for undecodable bytes; reads require existing files.",
        "- Writes enforce a 100,000-byte maximum and compile `.py` content before writing.",
        "- A per-file `Timeline` starts with the prior contents (or empty content), snapshots each successful write, supports undo and redo in its data structure. `Workspace.undo()` restores a previous snapshot.",
        "- Agent inspection is through Agno's local `Workspace` toolkit rooted at the project workspace, with only `read`, `list`, and `search` enabled and read size/line limits. Its tool name is simply `Workspace` in Agno; in code the project's own class is locally aliased as `ProjectWorkspace`.",
        "- Custom ZeroCode tools return error strings on workspace errors. Python runner launches `[sys.executable, script]`, captures stdout/stderr, times out after 10 seconds by default, and keeps only the final 3,000 characters.",
        "- The subprocess runner is **not** an OS/container sandbox; code can exercise the Python process's host permissions. The gateway `Router` is also not currently wired into the Streamlit agent.",
        "",
        "## Model configuration and environment",
        "",
        "- `GROQ_API_KEY` enables Groq Qwen and Groq GPT-OSS options; `OPENAI_API_KEY` enables OpenAI GPT-4.1 mini.",
        "- `ZEROCODE_MODEL` selects the default model by catalog key (currently `groq-qwen`, `groq-gpt-oss`, or `openai-mini`); otherwise the first available option is used.",
        "- `ZEROCODE_WORKSPACE` sets the Streamlit workspace root; default is `workspace` under the launch directory.",
        "- The CLI gateway bootstrap currently requires `GROQ_API_KEY` and uses placeholder provider quota limits.",
        "- Main dependencies are Agno with Groq extras, OpenAI SDK, and Streamlit. Development dependencies include pytest; optional `docs` group includes Matplotlib to regenerate PNG architecture diagrams.",
        "",
        "## Commands",
        "",
        "```bash",
        "uv sync",
        "export GROQ_API_KEY=your-key",
        "# Optional provider",
        "export OPENAI_API_KEY=your-key",
        "uv run pytest -q",
        "uv run streamlit run src/zerocode/ui/chat.py",
        "uv run zerocode \"Explain an LRU cache in one line\"",
        "# Optional: regenerate architecture PNGs",
        "uv sync --group docs",
        "uv run python scripts/generate_diagrams.py",
        "# Regenerate this handoff file",
        "uv run python scripts/build_context.py",
        "```",
        "",
        "## Tests and current evidence",
        "",
        "Tests are organized by adapters, agent/workspace, DSA core, and gateway behavior. The codebase includes tests for workspace path confinement, validation/history, agent tools/approvals, model availability, LRU behavior, heap ordering, quotas, breakers, and cache/token estimation. Refer to the current test source in the appendix and run the suite before relying on any plan. Historical recent verification included a 55-test pass before the latest Matplotlib diagram change; the diagram change itself was validated by repeated deterministic PNG regeneration and `git diff --check`.",
        "",
        "## Repository map",
        "",
        "| Path | Purpose |",
        "|---|---|",
        "| `src/zerocode/ui/chat.py` | Streamlit Agent and Workspace IDE tabs, session state, approvals. |",
        "| `src/zerocode/agent/agent.py` | Agno agent, built-in Workspace inspection toolkit, guarded project tool functions. |",
        "| `src/zerocode/agent/workspace.py` | Root confinement, listing/read/write validation, snapshots/undo. |",
        "| `src/zerocode/agent/timeline.py` | Doubly-linked-list-backed snapshot timeline. |",
        "| `src/zerocode/agent/sandbox.py` | Timeout-based Python subprocess runner (not a security sandbox). |",
        "| `src/zerocode/model_config.py` | Central provider/model catalog and factory. |",
        "| `src/zerocode/gateway/` | Router, provider selection, cache, quotas, breaker, queue, telemetry, token estimate. |",
        "| `src/zerocode/core/` | Custom linked list, LRU map, FNV hash. |",
        "| `src/zerocode/contracts/` | LLM request/response, provider protocol, clocks, typed errors. |",
        "| `src/zerocode/adapters/` | Groq provider adapter and chaos/failure mock. |",
        "| `tests/` | Unit and integration-oriented tests by subsystem. |",
        "| `scripts/generate_diagrams.py` | Matplotlib renderer for the four PNG architecture diagrams. |",
        "| `scripts/build_context.py` | Generator for this self-contained context document. |",
        "| `docs/architecture.md`, `docs/diagrams/` | Architecture explanation and generated PNG diagrams. |",
        "",
        "## Generated and binary assets (not inlined)",
        "",
        "The raster assets `artifacts/request-flow.png` and `docs/diagrams/{system-overview,request-lifecycle,workspace-safety,gateway-flow}.png` are not inlined; their generation logic is included in `scripts/generate_diagrams.py`. The generated dependency resolution file `uv.lock` is also not copied into this handoff; the direct dependency declarations are included from `pyproject.toml`.",
        "",
        "## Complete project text files (source, tests, docs, and config)",
        "",
        "Each following fenced section is the complete text content from the corresponding project file at this snapshot. This includes all Python application code and tests, docs, scripts, and hand-maintained package configuration. The generated dependency lockfile is intentionally omitted to keep the handoff focused and within practical LLM context limits; dependency ranges are in `pyproject.toml`.",
        "",
    ]

    for path in files:
        relative = path.relative_to(ROOT).as_posix()
        try:
            content = path.read_text(encoding="utf-8")
        except UnicodeDecodeError:
            continue
        sections.extend([
            f"### `{relative}`",
            "",
            f"````{code_language(path)}",
            content.rstrip("\n"),
            "````",
            "",
        ])
    return "\n".join(sections).rstrip() + "\n"


def main() -> None:
    OUTPUT.write_text(make_context(), encoding="utf-8")
    print(f"Wrote {OUTPUT.relative_to(ROOT)}")


if __name__ == "__main__":
    main()
````

### `scripts/demo_live.py`

````python
import os

from zerocode.adapters.groq_provider import GroqProvider
from zerocode.contracts.llm import LLMRequest
from zerocode.gateway.gateway import Gateway
from zerocode.gateway.quota_tracker import ProviderQuotaConfig

key = os.environ.get("GROQ_API_KEY")
if not key:
    raise SystemExit("Set GROQ_API_KEY first.")

# Placeholder limits, NOT Groq's real ones. Check your Groq dashboard and adjust.
gw = Gateway([GroqProvider(key)], {"groq": ProviderQuotaConfig(rpm_limit=20, tpm_limit=6000)})

for prompt in ["Say hi in 5 words.", "What is a linked list? One sentence.",
               "Say hi in 5 words."]:            # the 3rd repeats the 1st -> cache hit
    r = gw.complete(LLMRequest(prompt, max_tokens=60))
    print(f"[{r.provider}] cached={r.cached} tokens={r.tokens_used} | {r.text[:70]}")

print({k: gw.telemetry.count(k) for k in ("success", "cache_hit", "failure", "rate_limited")})
````

### `scripts/generate_diagrams.py`

````python
#!/usr/bin/env python3
"""Render ZeroCode architecture diagrams as PNGs with Matplotlib.

Install the optional diagram dependency with ``uv sync --group docs`` then run:
    python scripts/generate_diagrams.py

All content is encoded below from the repository's current architecture; output is
raster PNG (not SVG) for quick viewing in editors and documentation.
"""

from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.patches import FancyArrowPatch, FancyBboxPatch

OUT = Path(__file__).resolve().parents[1] / "docs" / "diagrams"
BG = "#F7F8FA"
INK = "#192638"
MUTED = "#526174"
TEAL = "#148A83"
BLUE = "#5066C4"
AMBER = "#C7831E"
RED = "#B65152"
PALE_TEAL = "#E5F3F0"
PALE_BLUE = "#E9EDFA"
PALE_AMBER = "#FBF0DD"
WHITE = "#FFFFFF"
GRID = "#DDE3EA"


def canvas(title: str, subtitle: str):
    fig, ax = plt.subplots(figsize=(16, 9), dpi=150)
    fig.patch.set_facecolor(BG)
    ax.set_facecolor(BG)
    ax.set_xlim(0, 100)
    ax.set_ylim(0, 100)
    ax.axis("off")
    ax.text(4, 94, title, fontsize=25, weight="bold", color=INK, va="top")
    ax.text(4, 88, subtitle, fontsize=11.5, color=MUTED, va="top")
    ax.text(4, 3, "ZeroCode  /  SYSTEM MAP", fontsize=8, weight="bold", color=MUTED)
    return fig, ax


def card(ax, x, y, w, h, title, body=(), color=BLUE, fill=WHITE, title_size=13, body_size=9.2):
    patch = FancyBboxPatch(
        (x, y), w, h,
        boxstyle="round,pad=0.65,rounding_size=2.2",
        linewidth=1.5, edgecolor=color, facecolor=fill, zorder=3,
    )
    ax.add_patch(patch)
    ax.text(x + 2, y + h - 3, title, fontsize=title_size, weight="bold", color=INK,
            ha="left", va="top", zorder=4)
    for i, line in enumerate(body):
        ax.text(x + 2, y + h - 8 - i * 4.1, line, fontsize=body_size, color=MUTED,
                ha="left", va="top", zorder=4)


def arrow(ax, start, end, label="", color=BLUE, rad=0, label_offset=(0, 0), style="-|>"):
    patch = FancyArrowPatch(
        start, end, arrowstyle=style, mutation_scale=15, linewidth=1.8,
        color=color, connectionstyle=f"arc3,rad={rad}", shrinkA=3, shrinkB=3,
        zorder=2,
    )
    ax.add_patch(patch)
    if label:
        x = (start[0] + end[0]) / 2 + label_offset[0]
        y = (start[1] + end[1]) / 2 + label_offset[1]
        ax.text(x, y, label, fontsize=8.2, color=color, weight="bold",
                ha="center", va="center", zorder=5,
                bbox={"boxstyle": "round,pad=0.25", "fc": BG, "ec": "none", "alpha": 0.96})


def finish(fig, name):
    OUT.mkdir(parents=True, exist_ok=True)
    fig.savefig(OUT / name, format="png", dpi=180, facecolor=BG,
                bbox_inches="tight", pad_inches=0.18)
    plt.close(fig)


def system_overview():
    fig, ax = canvas("ZeroCode system map", "Two distinct request paths: Streamlit uses Agno directly; the CLI uses the DSA gateway.")
    # Main agent path
    card(ax, 5, 59, 23, 19, "Streamlit UI", ["Agent chat + model picker", "Workspace IDE: edit / save", "diff / run / undo"], TEAL, PALE_TEAL)
    card(ax, 38, 62, 24, 19, "Agno Agent", ["Selected provider/model", "Chooses tools and iterates", "HITL pause for guarded actions"], BLUE, PALE_BLUE)
    card(ax, 73, 64, 22, 17, "LLM provider", ["Groq or OpenAI", "from model catalog"], AMBER, PALE_AMBER)
    arrow(ax, (28, 69), (38, 69), "prompt / reply", TEAL, label_offset=(0, 3))
    arrow(ax, (62, 74), (73, 74), "model request", BLUE, label_offset=(0, 3))
    arrow(ax, (73, 67), (62, 67), "model output", TEAL, label_offset=(0, -3))

    # Agent tools + workspace
    card(ax, 37, 31, 27, 17, "Workspace toolkit", ["Built-in read / list / search", "root-scoped inspection only"], TEAL, PALE_TEAL)
    card(ax, 70, 27, 26, 22, "ZeroCode guarded tools", ["write / edit / undo", "run_python (10s timeout)", "each requires approval"], AMBER, PALE_AMBER)
    card(ax, 5, 29, 24, 20, "Project workspace", ["Path confinement", "100 KB + Python syntax checks", "in-memory undo snapshots"], TEAL, WHITE)
    arrow(ax, (49, 62), (49, 48), "inspect / results", TEAL, label_offset=(-5, 0))
    arrow(ax, (56, 48), (56, 62), "tool results", BLUE, label_offset=(5, 0))
    arrow(ax, (64, 37), (70, 37), "mutations / run", AMBER, label_offset=(0, 3))
    arrow(ax, (70, 31), (29, 31), "validated file access", TEAL, rad=-0.12, label_offset=(0, -3))

    # Distinct DSA path ribbon
    ax.plot([5, 95], [15, 15], color=GRID, linewidth=1.2)
    ax.text(5, 11, "SEPARATE CLI / DSA PATH", color=BLUE, fontsize=9, weight="bold", va="top")
    ax.text(35, 11, "CLI  →  Gateway  →  LRU cache · quota / breaker · provider-ranking heap  →  adapter",
            color=INK, fontsize=9.5, va="top")
    finish(fig, "system-overview.png")


def request_lifecycle():
    fig, ax = canvas("Agent request lifecycle", "Agno manages the model/tool loop; Streamlit holds paused runs and gathers approval decisions.")
    card(ax, 4, 66, 17, 14, "1 · User", ["Submits request"], TEAL, PALE_TEAL)
    card(ax, 27, 66, 20, 14, "2 · Streamlit", ["agent.run(prompt)", "stores RunOutput"], BLUE, WHITE)
    card(ax, 54, 66, 20, 14, "3 · Agno Agent", ["model + tools", "chooses next step"], BLUE, PALE_BLUE)
    card(ax, 81, 66, 15, 14, "4 · Model", ["answer or", "tool call"], AMBER, PALE_AMBER, title_size=11.5, body_size=8.3)
    arrow(ax, (21, 73), (27, 73), color=TEAL)
    arrow(ax, (47, 73), (54, 73), color=BLUE)
    arrow(ax, (74, 73), (81, 73), color=BLUE)
    arrow(ax, (81, 68), (74, 68), color=TEAL)

    card(ax, 54, 40, 20, 14, "5 · Tool call", ["read / list / search", "or guarded action"], TEAL, PALE_TEAL)
    card(ax, 27, 40, 20, 14, "Approval pause", ["shows guarded tool", "and its arguments"], AMBER, PALE_AMBER)
    card(ax, 27, 14, 20, 14, "User decision", ["approve or reject", "all active requests"], AMBER, WHITE)
    card(ax, 54, 14, 20, 14, "Tool executes", ["approved action or", "unconfirmed read tool"], TEAL, PALE_TEAL)
    card(ax, 81, 14, 15, 14, "6 · Reply", ["final text shown", "in chat"], BLUE, PALE_BLUE, title_size=11.5, body_size=8)

    arrow(ax, (64, 66), (64, 54), color=BLUE)
    arrow(ax, (54, 46), (47, 46), color=AMBER)
    arrow(ax, (37, 40), (37, 28), color=AMBER)
    arrow(ax, (47, 21), (54, 21), color=AMBER)
    arrow(ax, (68, 40), (68, 28), color=TEAL)
    # Result loop routes around the left edge of the tool card, avoiding node text.
    ax.plot([54, 50, 50], [21, 21, 69], color=TEAL, linewidth=1.8, zorder=2)
    arrow(ax, (50, 69), (54, 69), color=TEAL)
    # Final reply path follows the far-right margin so it does not cross tool flow.
    ax.plot([70, 78, 98, 98], [66, 61, 61, 21], color=BLUE, linewidth=1.8, zorder=2)
    arrow(ax, (98, 21), (96, 21), color=BLUE)
    ax.text(4, 8, "A final model response exits the loop; tool output returns to the agent for the next turn.",
            fontsize=9, color=MUTED, va="center")
    finish(fig, "request-lifecycle.png")


def workspace_safety():
    fig, ax = canvas("Workspace operations & safety", "Agno handles inspection; ZeroCode owns validated writes, execution boundaries, and undo history.")
    ax.text(4, 82, "INSPECTION LANE", fontsize=9, weight="bold", color=TEAL)
    card(ax, 4, 65, 21, 14, "Agent request", ["read / list / search"], BLUE, PALE_BLUE)
    card(ax, 40, 65, 23, 14, "Workspace toolkit", ["built-in root-scoped tools"], TEAL, PALE_TEAL)
    card(ax, 76, 65, 20, 14, "Workspace data", ["read-only observations"], TEAL, WHITE)
    arrow(ax, (25, 72), (40, 72), color=BLUE)
    arrow(ax, (63, 72), (76, 72), color=TEAL)

    ax.plot([4, 96], [57, 57], color=GRID, linewidth=1.2)
    ax.text(4, 53, "MUTATION LANE", fontsize=9, weight="bold", color=AMBER)
    card(ax, 4, 34, 20, 15, "Agent or IDE", ["agent action requires", "approval; IDE is explicit"], BLUE, WHITE, body_size=8.7)
    card(ax, 32, 34, 20, 15, "Path guard", ["resolve inside root", "reject traversal / symlink"], TEAL, PALE_TEAL, body_size=8.7)
    card(ax, 60, 34, 20, 15, "ProjectWorkspace", ["size + Python syntax", "checks; snapshot history"], AMBER, PALE_AMBER, body_size=8.7)
    card(ax, 86, 34, 10, 15, "Disk", ["file"], TEAL, WHITE, title_size=11, body_size=8.3)
    arrow(ax, (24, 41), (32, 41), color=AMBER)
    arrow(ax, (52, 41), (60, 41), color=TEAL)
    arrow(ax, (80, 41), (86, 41), color=TEAL)
    arrow(ax, (86, 36), (80, 36), color=BLUE)
    ax.text(82.8, 31, "undo", fontsize=7.5, color=BLUE, ha="center")

    card(ax, 4, 11, 28, 13, "Python runner", [".py only · subprocess · 10s timeout"], AMBER, PALE_AMBER, body_size=8.5)
    card(ax, 39, 11, 57, 13, "Important limitation", ["Timeout-limited execution is not a security sandbox. Run only code you trust."], RED, WHITE, body_size=8.6)
    arrow(ax, (14, 34), (16, 24), "approved run", AMBER, label_offset=(8, 0))
    finish(fig, "workspace-safety.png")


def gateway_flow():
    fig, ax = canvas("DSA gateway request path", "CLI traffic path—separate from Streamlit’s direct Agno agent call.")
    card(ax, 5, 68, 18, 15, "CLI", ["prompt → LLMRequest"], TEAL, PALE_TEAL)
    card(ax, 34, 68, 22, 15, "Gateway", ["complete() routes now", "run_next() pops queue"], BLUE, PALE_BLUE)
    card(ax, 68, 68, 25, 15, "Response cache", ["custom LRUMap", "prompt + max_tokens key"], TEAL, WHITE)
    arrow(ax, (23, 75), (34, 75), color=TEAL)
    arrow(ax, (56, 75), (68, 75), color=BLUE)
    arrow(ax, (68, 70), (56, 70), "hit: return cached response", TEAL, rad=0.18, label_offset=(0, -4))

    card(ax, 68, 39, 25, 16, "Provider selector", ["headroom max-heap", "checks quota + breaker"], AMBER, PALE_AMBER)
    card(ax, 68, 12, 25, 15, "Provider adapter", ["GroqProvider → external API"], TEAL, PALE_TEAL)
    card(ax, 36, 39, 23, 16, "Quota + breaker", ["sliding request/token windows", "cooldown + breaker states"], BLUE, WHITE, body_size=8.5)
    card(ax, 5, 39, 23, 16, "Result + telemetry", ["success / failure / 429", "cache on success; return"], BLUE, PALE_BLUE, body_size=8.5)
    arrow(ax, (80, 68), (80, 55), "miss: estimate + rank", BLUE, label_offset=(9, 0))
    arrow(ax, (68, 47), (59, 47), color=BLUE)
    arrow(ax, (59, 51), (68, 51), color=TEAL, rad=0.2)
    arrow(ax, (80, 39), (80, 27), "selected provider", AMBER, label_offset=(9, 0))
    arrow(ax, (68, 18), (28, 43), "response / failure", TEAL, rad=-0.08, label_offset=(0, -3))
    arrow(ax, (16, 55), (40, 68), "LLMResponse", TEAL, rad=0.12, label_offset=(-2, 4))

    card(ax, 5, 12, 23, 15, "Priority queue", ["custom min-heap", "optional submit / pop"], AMBER, WHITE)
    ax.text(5, 7, "Queued requests dispatch through run_next(); direct complete() routes immediately.",
            fontsize=9, color=MUTED, va="center")
    finish(fig, "gateway-flow.png")


def main():
    system_overview()
    request_lifecycle()
    workspace_safety()
    gateway_flow()
    print(f"Rendered four PNG diagrams to {OUT}")


if __name__ == "__main__":
    main()
````

### `src/zerocode/__init__.py`

````python
def main() -> None:
    from .__main__ import main as run

    run()
````

### `src/zerocode/__main__.py`

````python
import argparse

from .bootstrap import build_gateway
from .contracts.llm import LLMRequest


def main() -> None:
    parser = argparse.ArgumentParser(prog="zerocode")
    parser.add_argument("prompt", help="send a prompt through the DSA gateway")
    args = parser.parse_args()
    response = build_gateway().complete(LLMRequest(args.prompt, max_tokens=300))
    print(f"[{response.provider}] {response.text}")


if __name__ == "__main__":
    main()
````

### `src/zerocode/adapters/chaos_mock.py`

````python
import random

from ..contracts.errors import ProviderDown, RateLimited
from ..contracts.llm import LLMRequest, LLMResponse



class ChaosMockProvider:
    """Fake provider that fails on command. Seeded, so runs are reproducible."""

    def __init__(self, name: str, fail_rate: float = 0.0,
                 rate_limit_rate: float = 0.0, seed: int = 0) -> None:
        self.name = name
        self.fail_rate = fail_rate
        self.rate_limit_rate = rate_limit_rate
        self.down = False  # flip to True to simulate a full outage
        self.calls = 0
        self._rng = random.Random(seed)

    def complete(self, req: LLMRequest) -> LLMResponse:
        self.calls += 1
        if self.down:
            raise ProviderDown(self.name)
        r = self._rng.random()
        if r < self.rate_limit_rate:
            raise RateLimited(30.0)
        if r < self.rate_limit_rate + self.fail_rate:
            raise ProviderDown(self.name)

        tokens = max(1, len(req.prompt) // 4) + 20
        return LLMResponse(f"mock answer from {self.name}", self.name, tokens)
````

### `src/zerocode/adapters/groq_provider.py`

````python
from openai import APIConnectionError, APIStatusError, OpenAI, RateLimitError

from ..contracts.errors import ProviderDown, ProviderError, RateLimited
from ..contracts.llm import LLMRequest, LLMResponse
from ..model_config import load_model_config


class GroqProvider:
    name = "groq"

    def __init__(
        self,
        api_key: str,
        model: str | None = None,
        fallback_model: str | None = None,
        client: OpenAI | None = None,
    ) -> None:
        configured = load_model_config()
        self._model = model or configured.groq_primary
        self._fallback_model = fallback_model or configured.groq_fallback
        # max_retries=0: the SDK retries silently by default, which would hide
        # failures from our circuit breaker. The gateway does the failover.
        self._client = client or OpenAI(
            api_key=api_key,
            base_url="https://api.groq.com/openai/v1",
            max_retries=0,
            timeout=30,
        )

    def complete(self, req: LLMRequest) -> LLMResponse:
        try:
            try:
                r = self._client.chat.completions.create(
                    model=self._model,
                    messages=[{"role": "user", "content": req.prompt}],
                    max_tokens=req.max_tokens,
                )
            except APIStatusError as e:
                # GPT-OSS on Groq can occasionally emit a native tool call even
                # though this app uses a plain-text TOOL: protocol and sends no
                # tools. Groq rejects that response with this specific 400.
                # Retry on the centrally configured alternate model rather
                # than returning an immediate provider failure to the user.
                if e.status_code != 400 or "Tool choice is none" not in str(e):
                    raise
                r = self._client.chat.completions.create(
                    model=self._fallback_model,
                    messages=[{"role": "user", "content": req.prompt}],
                    max_tokens=req.max_tokens,
                )
        except RateLimitError as e:  # 429 (before APIStatusError, its parent)
            raw = e.response.headers.get("retry-after", "30")
            try:
                wait = float(raw)
            except ValueError:
                wait = 30.0
            raise RateLimited(wait) from e
        except APIConnectionError as e:  # timeout, network down
            raise ProviderDown(f"groq: {e}") from e
        except APIStatusError as e:
            if e.status_code >= 500:
                raise ProviderDown(f"groq: HTTP {e.status_code}") from e
            raise ProviderError(f"groq: HTTP {e.status_code}: {e.message}") from e

        text = r.choices[0].message.content or ""
        tokens = r.usage.total_tokens if r.usage else len(req.prompt) // 4 + 20
        return LLMResponse(text, self.name, tokens)
````

### `src/zerocode/agent/__init__.py`

````python

````

### `src/zerocode/agent/agent.py`

````python
"""Build the Agno coding agent with ZeroCode's guarded workspace actions."""

from agno.agent import Agent
from agno.tools import tool
from agno.tools.workspace import Workspace

from ..model_config import create_model
from .sandbox import run_python as execute_python
from .workspace import Workspace as ProjectWorkspace, WorkspaceError

INSTRUCTIONS = """You are a coding assistant working only in the supplied workspace.
Use the workspace tools to inspect files before changing them. Writes, edits, runs,
and undo actions require user approval. Run Python only with run_python. Keep
changes small, test them when useful, and report results accurately."""


def workspace_tools(workspace: ProjectWorkspace) -> list:
    """Expose Agno's read/list/search tools and ZeroCode's controlled mutations."""
    read_tools = Workspace(
        root=workspace.root,
        allowed=["read", "list", "search"],
        max_file_length=100_000,
        max_file_lines=2_000,
    )

    @tool(requires_confirmation=True)
    def write_file(path: str, content: str) -> str:
        """Create or replace a workspace file, preserving validation and undo history.

        Args:
            path: Workspace-relative file path.
            content: Complete new file contents.
        """
        try:
            saved = workspace.write(path, content)
            return f"Wrote {saved} ({len(content.encode('utf-8'))} bytes)."
        except WorkspaceError as exc:
            return f"Error: {exc}"

    @tool(requires_confirmation=True)
    def edit_file(path: str, old_str: str, new_str: str, replace_all: bool = False) -> str:
        """Replace an exact string in a workspace file.

        Args:
            path: Workspace-relative file path.
            old_str: Exact existing text to replace (must be unique unless replace_all).
            new_str: Replacement text.
            replace_all: Replace every match instead of requiring a unique match.
        """
        try:
            if not old_str:
                return "Error: old_str cannot be empty."
            before = workspace.read(path)
            matches = before.count(old_str)
            if not matches:
                return f"Error: text not found in {path}."
            if not replace_all and matches != 1:
                return f"Error: found {matches} matches in {path}; provide a unique string."
            after = before.replace(old_str, new_str) if replace_all else before.replace(old_str, new_str, 1)
            saved = workspace.write(path, after)
            return f"Edited {saved} ({matches} replacement(s))."
        except WorkspaceError as exc:
            return f"Error: {exc}"

    @tool(requires_confirmation=True)
    def run_python(path: str) -> str:
        """Run a Python file in the workspace with the timeout-limited runner.

        Args:
            path: Workspace-relative Python file to execute.
        """
        try:
            file_path = workspace.resolve(path)
            if not file_path.is_file() or file_path.suffix != ".py":
                return f"ERROR: not a Python file in the workspace: {path}"
            result = execute_python(file_path)
            return ("OK\n" if result.ok else "FAILED\n") + result.output
        except WorkspaceError as exc:
            return f"ERROR: {exc}"

    @tool(requires_confirmation=True)
    def undo_file(path: str) -> str:
        """Undo the latest workspace write or edit.

        Args:
            path: Workspace-relative file path to restore.
        """
        try:
            return f"Restored {workspace.undo(path)}."
        except WorkspaceError as exc:
            return f"ERROR: {exc}"

    return [read_tools, write_file, edit_file, run_python, undo_file]


def create_agent(model_key: str, workspace: ProjectWorkspace) -> Agent:
    """Build an Agno agent for the selected provider/model and workspace."""
    return Agent(
        name="ZeroCode",
        model=create_model(model_key),
        tools=workspace_tools(workspace),
        instructions=INSTRUCTIONS,
        markdown=True,
    )
````

### `src/zerocode/agent/sandbox.py`

````python
import subprocess
import sys
from dataclasses import dataclass
from pathlib import Path


@dataclass(frozen=True)
class RunResult:
    ok: bool
    output: str          # stdout + stderr, tail only
    timed_out: bool = False


def run_python(script: Path, timeout: float = 10.0) -> RunResult:
    """Run a script in a subprocess with a timeout.
    NOT a security sandbox: only run code you trust."""
    try:
        p = subprocess.run([sys.executable, str(script)], cwd=script.parent,
                           capture_output=True, text=True, timeout=timeout)
    except subprocess.TimeoutExpired:
        return RunResult(False, f"timed out after {timeout}s", True)
    return RunResult(p.returncode == 0, (p.stdout + p.stderr)[-3000:])
````

### `src/zerocode/agent/timeline.py`

````python
from ..core.doubly_linked_list import DoublyLinkedList


class Timeline:
    def __init__(self, initial: str) -> None:
        self._list = DoublyLinkedList()
        self._cursor = self._list.push_back(initial)   # push_back returns the node
    def current(self) -> str:
        return self._cursor.value

    def can_undo(self) -> bool:
        return self._cursor.prev is not self._list._head

    def can_redo(self) -> bool:
        return self._cursor.next is not self._list._tail

    def undo(self) -> str:
        if self.can_undo():
            self._cursor = self._cursor.prev
        return self.current()

    def redo(self) -> str:
        if self.can_redo():
            self._cursor = self._cursor.next
        return self.current()

    def commit(self, snapshot: str) -> None:
        while self.can_redo():
            self._list.remove(self._cursor.next)   # delete the redo branch
        self._cursor = self._list.push_back(snapshot)  # append, move cursor

    def history(self) -> list[str]:
        out = []
        node = self._list._head.next                 # first real node
        while node is not self._list._tail:
            out.append(node.value)
            node = node.next
        return out
````

### `src/zerocode/agent/workspace.py`

````python
from pathlib import Path

from .timeline import Timeline

MAX_FILE_BYTES = 100_000
MAX_LISTED = 200


class WorkspaceError(Exception):
    """A tool call was refused (bad path, too big, syntax error...)."""


class Workspace:
    """The only folder the agent may touch. Every write is a Timeline snapshot."""

    def __init__(self, root: Path) -> None:
        self.root = root.resolve()
        self.root.mkdir(parents=True, exist_ok=True)
        self._timelines: dict[str, Timeline] = {}

    def resolve(self, rel: str) -> Path:
        p = (self.root / rel).resolve()          # follows symlinks and ".."
        if not p.is_relative_to(self.root):
            raise WorkspaceError(f"path escapes the workspace: {rel}")
        return p

    def list_files(self) -> list[str]:
        out = []
        for p in self.root.rglob("*"):
            rel = p.relative_to(self.root)
            if p.is_file() and not any(part.startswith(".") or part == "__pycache__"
                                       for part in rel.parts):
                out.append(str(rel))
        return sorted(out)[:MAX_LISTED]

    def read(self, rel: str) -> str:
        p = self.resolve(rel)
        if not p.is_file():
            raise WorkspaceError(f"no such file: {rel}")
        return p.read_text(errors="replace")

    def write(self, rel: str, content: str) -> str:
        p = self.resolve(rel)
        if p == self.root or p.is_dir():
            raise WorkspaceError(f"not a file path: {rel}")
        if len(content.encode()) > MAX_FILE_BYTES:
            raise WorkspaceError("file too large")
        if p.suffix == ".py":
            try:
                compile(content, rel, "exec")
            except SyntaxError as e:
                raise WorkspaceError(f"refused, syntax error: {e}") from e
        key = str(p.relative_to(self.root))
        tl = self._timelines.get(key)
        if tl is None:                           # first snapshot = what was there before
            tl = Timeline(p.read_text() if p.exists() else "")
            self._timelines[key] = tl
        tl.commit(content)
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(content)
        return key

    def undo(self, rel: str) -> str:
        p = self.resolve(rel)
        key = str(p.relative_to(self.root))
        tl = self._timelines.get(key)
        if tl is None or not tl.can_undo():
            raise WorkspaceError(f"nothing to undo for {rel}")
        p.write_text(tl.undo())
        return key
        
````

### `src/zerocode/bootstrap.py`

````python
import os

from .adapters.groq_provider import GroqProvider
from .gateway.gateway import Gateway
from .gateway.quota_tracker import ProviderQuotaConfig


def build_gateway() -> Gateway:
    key = os.environ.get("GROQ_API_KEY")
    if not key:
        raise SystemExit("Set GROQ_API_KEY first.")
    # placeholder limits: set them from your Groq dashboard
    return Gateway([GroqProvider(key)], {"groq": ProviderQuotaConfig(20, 12000)})

    
````

### `src/zerocode/contracts/clock.py`

````python
import time
from typing import Protocol


class Clock(Protocol):
    def now(self) -> float: ...


class SystemClock:
    def now(self) -> float:
        return time.monotonic()


class FakeClock:
    def __init__(self, start: float = 0.0) -> None:
        self._t = start

    def now(self) -> float:
        return self._t

    def advance(self, seconds: float) -> None:
        self._t += seconds
````

### `src/zerocode/contracts/errors.py`

````python
class ProviderError(Exception):
    """A single provider failed."""


class RateLimited(ProviderError):
    def __init__(self, retry_after: float = 30.0) -> None:
        super().__init__(f"rate limited, retry after {retry_after}s")
        self.retry_after = retry_after


class ProviderDown(ProviderError):
    pass


class AllProvidersFailed(Exception):
    """Every provider in the chain failed or was blocked."""
````

### `src/zerocode/contracts/llm.py`

````python
from dataclasses import dataclass


@dataclass(frozen=True)
class LLMRequest:
    prompt: str
    max_tokens: int = 256
    priority: int = 1  # lower number = more urgent


@dataclass(frozen=True)
class LLMResponse:
    text: str
    provider: str
    tokens_used: int
    cached: bool = False
````

### `src/zerocode/contracts/provider.py`

````python
from typing import Protocol

from .llm import LLMRequest, LLMResponse


class Provider(Protocol):
    name: str

    def complete(self, req: LLMRequest) -> LLMResponse: ...
````

### `src/zerocode/core/__init__.py`

````python

````

### `src/zerocode/core/doubly_linked_list.py`

````python
class Node:
    __slots__ = ("next", "prev", "value")

    def __init__(self, value=None):
        self.value = value
        self.prev = None
        self.next = None


class DoublyLinkedList:
    def __init__(self):
        self._head = Node()  # sentinel
        self._tail = Node()  # sentinel
        self._head.next = self._tail
        self._tail.prev = self._head
        self._size = 0

    def __len__(self):
        return self._size

    def _insert_between(self, prev: Node, nxt: Node, value) -> Node:
        """Create a node holding value between prev and nxt. Return it. _size += 1."""
        n = Node(value)
        n.prev = prev
        n.next = nxt
        prev.next = n
        nxt.prev = n
        self._size += 1
        return n

    def push_front(self, value) -> Node:  # returns the node so callers can keep it

        return self._insert_between(self._head, self._head.next, value)

    def push_back(self, value) -> Node:

        return self._insert_between(self._tail.prev, self._tail, value)

    def remove(self, node: Node) -> None:
        """Unlink node in O(1). _size -= 1.
        Afterwards set node.prev = node.next = None.
        If node.prev is None (already removed), raise ValueError."""

        if node.prev is None or node.next is None:
            raise ValueError("There is an error with node given.")
        self._unlink(node)

        node.prev = node.next = None
        self._size -= 1

    def pop_front(self):

        if self._size == 0:
            raise IndexError("Pop from empty list")
        n = self._head.next
        self.remove(n)

        return n.value

        # remove and return the value. Empty -> IndexError

    def pop_back(self):

        if self._size == 0:
            raise IndexError("Pop from empty list")
        n = self._tail.prev
        self.remove(n)

        return n.value

    def move_to_front(self, node: Node) -> None:
        """Move an existing node to the front without creating a new one."""
        if node.prev is None or node.next is None:
            raise ValueError("node is not in the list")
        if node.prev is self._head:  # already at the front
            return
        # unlink
        self._unlink(node)

        first = self._head.next
        node.next = first
        node.prev = self._head
        first.prev = node
        self._head.next = node

    def __iter__(self):
        n = self._head.next
        while n is not self._tail:
            yield n.value

            n = n.next

        # yield values front -> back

    def __reversed__(
        self,
    ):  # yield values back -> front (this tests your prev pointers)
        n = self._tail.prev
        while n is not self._head:
            yield n.value

            n = n.prev

    def _unlink(self, node):
        node.prev.next = node.next
        node.next.prev = node.prev
````

### `src/zerocode/core/fnv_hash.py`

````python
FNV_OFFSET_32 = 0x811C9DC5
FNV_PRIME_32 = 0x01000193
MASK_32 = 0xFFFFFFFF


def fnv1a_32(text: str) -> int:
    """Stable 32-bit FNV-1a hash of text (UTF-8). Same input -> same output, every run."""
    h = FNV_OFFSET_32
    for byte in text.encode("utf"):
        h ^= byte
        h = (h * FNV_PRIME_32) & MASK_32

    return h
````

### `src/zerocode/core/lru_map.py`

````python
from zerocode.core.doubly_linked_list import DoublyLinkedList


class LRUMap:
    """Fixed-capacity cache. When full, evicts the least recently used key.

    State:
        _cap    : int                  max number of keys
        _nodes  : dict                 key -> Node in _order
        _order  : DoublyLinkedList     front = most recent, back = oldest
                                       each node's value is the tuple (key, value)
    """

    def __init__(self, capacity: int) -> None:
        """Store capacity and create the empty dict and DLL.
        Raise ValueError if capacity < 1."""
        if capacity < 1:
            raise ValueError("Capacity should be >= 1")
        self._cap = capacity
        self._nodes = {}
        self._order = DoublyLinkedList()

    def __len__(self) -> int:
        """Number of keys currently stored."""
        return len(self._nodes)

    def __contains__(self, key) -> bool:
        """True if key is stored. Must NOT change recency order."""
        return key in self._nodes

    def get(self, key, default=None):
        """Miss  -> return default.
        Hit   -> mark the key as most recently used, return its value."""
        node = self._nodes.get(key)
        if node is None:
            return default

        self._order.move_to_front(node)

        return node.value[1]

    def put(self, key, value) -> None:
        """Existing key -> replace its value, mark it most recent. Size unchanged.
        New key      -> insert as most recent. If size now exceeds capacity,
                        evict the oldest entry (from BOTH _order and _nodes)."""

        node = self._nodes.get(key)
        if node is not None:
            node.value = (key, value)

            self._order.move_to_front(node)

            return

        self._nodes[key] = self._order.push_front((key, value))

        if len(self._nodes) > self._cap:
            old_key, _ = self._order.pop_back()
            del self._nodes[old_key]
````

### `src/zerocode/gateway/circuit_breaker.py`

````python
from dataclasses import dataclass
from enum import Enum


class State(Enum):
    CLOSED = "closed"
    OPEN = "open"
    HALF_OPEN = "half_open"


@dataclass
class _Entry:
    state: State = State.CLOSED
    failures: int = 0
    opened_at: float = 0.0


class CircuitBreaker:
    def __init__(
        self, failure_threshold: int = 3, recovery_timeout: float = 30.0
    ) -> None:
        self._threshold = failure_threshold
        self._timeout = recovery_timeout
        self._entries: dict[str, _Entry] = {}

    def _entry(self, provider: str) -> _Entry:
        return self._entries.setdefault(provider, _Entry())

    def state(self, provider: str) -> State:
        return self._entry(provider).state

    def record_success(self, provider: str) -> None:
        e = self._entry(provider)
        e.state = State.CLOSED
        e.failures = 0

    def record_failure(self, provider: str, now: float) -> None:
        e = self._entry(provider)
        e.failures += 1
        if e.state is State.HALF_OPEN or e.failures >= self._threshold:
            e.state = State.OPEN
            e.opened_at = now

    def can_execute(self, provider: str, now: float) -> bool:
        e = self._entry(provider)
        if e.state is State.OPEN:
            if now - e.opened_at >= self._timeout:
                e.state = State.HALF_OPEN
                return True
            return False
        return True
````

### `src/zerocode/gateway/gateway.py`

````python
from ..contracts.clock import Clock, SystemClock
from ..contracts.llm import LLMRequest, LLMResponse
from ..contracts.provider import Provider
from .circuit_breaker import CircuitBreaker
from .quota_tracker import ProviderQuotaConfig, QuotaTracker
from .request_queue import RequestQueue
from .response_cache import ResponseCache
from .router import Router
from .telemetry import Telemetry


class Gateway:
    """The one object the rest of the app talks to."""

    def __init__(self, providers: list[Provider],
                 quotas: dict[str, ProviderQuotaConfig],
                 clock: Clock | None = None, cache_capacity: int = 256,
                 failure_threshold: int = 3, recovery_timeout: float = 30.0) -> None:
        self.clock = clock or SystemClock()
        self.telemetry = Telemetry()
        self.cache = ResponseCache(cache_capacity)
        self.quota = QuotaTracker(quotas)
        self.breaker = CircuitBreaker(failure_threshold, recovery_timeout)
        self._queue = RequestQueue()
        self.provider_names = [p.name for p in providers]
        self._router = Router(
            {p.name: p for p in providers}, [p.name for p in providers],
            self.quota, self.breaker, self.cache, self.telemetry, self.clock,
        )

    def complete(self, req: LLMRequest) -> LLMResponse:
        return self._router.route(req)

    def submit(self, req: LLMRequest) -> None:
        self._queue.push(req)

    def run_next(self) -> LLMResponse:
        return self._router.route(self._queue.pop())

    def pending(self) -> int:
        return len(self._queue)

    def stats(self) -> dict:
        now = self.clock.now()
        return {
            "events": {k: self.telemetry.count(k) for k in
                       ("success", "cache_hit", "failure", "rate_limited", "all_failed")},
            "cache": {"hits": self.cache.hits, "misses": self.cache.misses},
            "providers": {
                n: {"breaker": self.breaker.state(n).value,
                    "headroom": round(self.quota.headroom_ratio(n, now), 2)}
                for n in self.provider_names
            },
        }
````

### `src/zerocode/gateway/provider_selector.py`

````python
import heapq

from .circuit_breaker import CircuitBreaker
from .quota_tracker import QuotaTracker


def rank_providers(
    chain: list[str],
    quota: QuotaTracker,
    breaker: CircuitBreaker,
    est_tokens: int,
    now: float,
) -> list[str]:
    heap: list[tuple[float, int, str]] = []
    for order, name in enumerate(chain):
        if not breaker.can_execute(name, now):
            continue
        if not quota.can_send(name, est_tokens, now):
            continue

        heapq.heappush(heap, (-quota.headroom_ratio(name, now), order, name))
    return [heapq.heappop(heap)[2] for _ in range(len(heap))]
````

### `src/zerocode/gateway/quota_tracker.py`

````python
from collections import deque
from dataclasses import dataclass


@dataclass(frozen=True)
class ProviderQuotaConfig:
    rpm_limit: int  # max requests per window
    tpm_limit: int  # max tokens per window
    window_sec: float = 60.0


class QuotaTracker:
    def __init__(self, configs: dict[str, ProviderQuotaConfig]) -> None:
        self._cfg = configs
        self._req_times: dict[str, deque[float]] = {p: deque() for p in configs}
        self._tok_events: dict[str, deque[tuple[float, int]]] = {
            p: deque() for p in configs
        }
        self._tok_totals: dict[str, int] = {p: 0 for p in configs}
        self._cooldown_until: dict[str, float] = {p: 0.0 for p in configs}

    def _evict_old(self, provider: str, now: float) -> None:
        """Drop everything older than the window from BOTH deques.
        cutoff = now - window_sec. Pop from the LEFT while timestamp <= cutoff.
        For each popped token event, subtract its tokens from _tok_totals."""

        cfg = self._cfg[provider]
        cutoff = now - cfg.window_sec
        reqs = self._req_times[provider]
        toks = self._tok_events[provider]

        while reqs and reqs[0] <= cutoff:
            reqs.popleft()

        while toks and toks[0][0] <= cutoff:
            _, n = toks.popleft()  # _  = time, n = tokens
            self._tok_totals[provider] = self._tok_totals[provider] - n

    def can_send(self, provider: str, estimated_tokens: int, now: float) -> bool:
        """False if in cooldown (now < cooldown_until).
        Otherwise evict, then False if requests + 1 > rpm_limit
        or tokens + estimated_tokens > tpm_limit. Else True.
        Must NOT record anything."""
        if now < self._cooldown_until[provider]:
            return False

        self._evict_old(provider, now)
        reqs = self._req_times[provider]
        cfg = self._cfg[provider]
        used_toks = self._tok_totals[provider]
        if len(reqs) + 1 > cfg.rpm_limit:
            return False

        if used_toks + estimated_tokens > cfg.tpm_limit:
            return False

        return True



    def record_usage(self, provider: str, tokens: int, now: float) -> None:
        """Evict, then append now to _req_times, (now, tokens) to _tok_events,
        and add tokens to _tok_totals."""
        p = provider
        self._evict_old(provider, now)
        self._req_times[p].append(now)
        self._tok_events[p].append((now, tokens))
        self._tok_totals[provider] += tokens

    def mark_rate_limited(
        self, provider: str, retry_after_sec: float, now: float
    ) -> None:
        """Provider sent a 429. Block it until now + retry_after_sec."""
        self._cooldown_until[provider] = now + retry_after_sec

    def headroom_ratio(self, provider: str, now: float) -> float:
        """0.0 if in cooldown. Otherwise evict, then
        min(1 - req_used/rpm_limit, 1 - tok_used/tpm_limit), clamped to [0, 1].
        1.0 = totally free, 0.0 = full. The provider selector will use this."""
        if now < self._cooldown_until[provider]:
            return 0.0
        self._evict_old(provider, now)
        reqs_used = len(self._req_times[provider])
        cfg = self._cfg[provider]
        toks_used = self._tok_totals[provider]

        ratio =min(1.0,1 - reqs_used/cfg.rpm_limit, 1 - toks_used/cfg.tpm_limit)
        return max(0.0, ratio)
````

### `src/zerocode/gateway/request_queue.py`

````python
import heapq
import itertools

from ..contracts.llm import LLMRequest


class RequestQueue:


    def __init__(self) -> None:
        self._heap: list[tuple[int, int, LLMRequest]] = []
        self._counter = itertools.count()

    def push(self, req: LLMRequest) -> None:
        heapq.heappush(self._heap, (req.priority, next(self._counter), req))

    def pop(self) -> LLMRequest:
        if not self._heap:
            raise IndexError("queue is empty")
        return heapq.heappop(self._heap)[2]

    def __len__(self) -> int:
        return len(self._heap)
````

### `src/zerocode/gateway/response_cache.py`

````python
from dataclasses import replace

from ..contracts.llm import LLMRequest, LLMResponse
from ..core.lru_map import LRUMap


def cache_key(req: LLMRequest) -> tuple[str, int]:
    """Whitespace-normalized prompt + max_tokens."""
    return (" ".join(req.prompt.split()), req.max_tokens)


class ResponseCache:
    def __init__(self, capacity: int = 256) -> None:
        self._map = LRUMap(capacity)
        self.hits = 0
        self.misses = 0

    def get(self, req: LLMRequest) -> LLMResponse | None:
        resp = self._map.get(cache_key(req))
        if resp is None:
            self.misses += 1
            return None
        self.hits += 1
        return replace(resp, cached=True)

    def put(self, req: LLMRequest, resp: LLMResponse) -> None:
        self._map.put(cache_key(req), resp)
````

### `src/zerocode/gateway/router.py`

````python
from ..contracts.clock import Clock
from ..contracts.errors import AllProvidersFailed, ProviderError, RateLimited
from ..contracts.llm import LLMRequest, LLMResponse
from ..contracts.provider import Provider
from .circuit_breaker import CircuitBreaker
from .provider_selector import rank_providers
from .quota_tracker import QuotaTracker
from .response_cache import ResponseCache
from .telemetry import Telemetry
from .token_estimator import estimate_request


class Router:
    def __init__(
        self,
        providers: dict[str, Provider],
        chain: list[str],
        quota: QuotaTracker,
        breaker: CircuitBreaker,
        cache: ResponseCache,
        telemetry: Telemetry,
        clock: Clock,
    ) -> None:
        self._providers = providers
        self._chain = chain
        self._quota = quota
        self._breaker = breaker
        self._cache = cache
        self._tel = telemetry
        self._clock = clock

    def route(self, req: LLMRequest) -> LLMResponse:
        now = self._clock.now()

        cached = self._cache.get(req)
        if cached is not None:
            self._tel.log(now, "cache_hit", cached.provider)
            return cached

        est = estimate_request(req)
        last_error: Exception | None = None
        for name in rank_providers(self._chain, self._quota, self._breaker, est, now):
            try:
                resp = self._providers[name].complete(req)
            except RateLimited as e:
                last_error = e
                self._quota.mark_rate_limited(name, e.retry_after, now)
                self._tel.log(now, "rate_limited", name)
            except ProviderError as e:
                last_error = e
                self._breaker.record_failure(name, now)
                self._tel.log(now, "failure", name)
            else:
                self._breaker.record_success(name)
                self._quota.record_usage(name, resp.tokens_used, now)
                self._cache.put(req, resp)
                self._tel.log(now, "success", name)
                return resp

        self._tel.log(now, "all_failed")
        raise AllProvidersFailed(
            f"no provider could serve the request (last error: {last_error})"
        ) from last_error
````

### `src/zerocode/gateway/telemetry.py`

````python
import math
from collections import deque
from dataclasses import dataclass


@dataclass(frozen=True)
class Event:
    t: float
    kind: str       # cache_hit | success | failure | rate_limited | all_failed
    provider: str = ""


class Telemetry:
    def __init__(self, max_events: int = 1000) -> None:
        self.events: deque[Event] = deque(maxlen=max_events)  # old events fall off
        self._counts: dict[str, int] = {}

    def log(self, t: float, kind: str, provider: str = "") -> None:
        self.events.append(Event(t, kind, provider))
        self._counts[kind] = self._counts.get(kind, 0) + 1

    def count(self, kind: str) -> int:
        return self._counts.get(kind, 0)


def percentile(values: list[float], p: float) -> float:
    """Nearest-rank percentile, p in [0, 100]."""
    if not values:
        raise ValueError("no values")
    ordered = sorted(values)  # prototype: swap for your merge sort later
    k = math.ceil(p / 100 * len(ordered)) - 1
    return ordered[max(0, min(k, len(ordered) - 1))]
````

### `src/zerocode/gateway/token_estimator.py`

````python
from ..contracts.llm import LLMRequest


def estimate_tokens(text: str) -> int:
    """Rough heuristic: ~4 characters per token. Not exact."""
    return max(1, len(text) // 4)


def estimate_request(req: LLMRequest) -> int:
    return estimate_tokens(req.prompt) + req.max_tokens
````

### `src/zerocode/model_config.py`

````python
"""Small model catalog used by the Streamlit picker and Agno agent.

Add a model by adding one ModelOption. New provider SDKs can be declared as
optional dependencies alongside the provider's model class in Agno.
"""

from dataclasses import dataclass
import importlib
import os


@dataclass(frozen=True)
class ModelOption:
    key: str
    label: str
    module: str
    class_name: str
    model_id: str
    api_key_env: str


MODEL_OPTIONS = (
    ModelOption(
        "groq-qwen", "Groq · Qwen 3.8 27B", "agno.models.groq", "Groq",
        "qwen/qwen3.8-27b", "GROQ_API_KEY",
    ),
    ModelOption(
        "groq-gpt-oss", "Groq · GPT-OSS 20B", "agno.models.groq", "Groq",
        "openai/gpt-oss-20b", "GROQ_API_KEY",
    ),
    ModelOption(
        "openai-mini", "OpenAI · GPT-4.1 mini", "agno.models.openai", "OpenAIChat",
        "gpt-4.1-mini", "OPENAI_API_KEY",
    ),
)


def available_models() -> tuple[ModelOption, ...]:
    """Only offer models whose provider credentials are configured."""
    return tuple(option for option in MODEL_OPTIONS if os.environ.get(option.api_key_env))


@dataclass(frozen=True)
class GatewayModels:
    groq_primary: str
    groq_fallback: str


def load_model_config() -> GatewayModels:
    """Legacy gateway model IDs, sourced from this same central catalog."""
    return GatewayModels(
        os.environ.get("ZEROCODE_GROQ_MODEL", MODEL_OPTIONS[0].model_id),
        os.environ.get("ZEROCODE_GROQ_FALLBACK_MODEL", MODEL_OPTIONS[1].model_id),
    )


def default_model_key(options: tuple[ModelOption, ...] | None = None) -> str:
    choices = options if options is not None else available_models()
    requested = os.environ.get("ZEROCODE_MODEL")
    if requested and any(option.key == requested for option in choices):
        return requested
    return choices[0].key if choices else ""


def create_model(model_key: str):
    option = next((item for item in MODEL_OPTIONS if item.key == model_key), None)
    if option is None:
        raise ValueError(f"Unknown model selection: {model_key}")
    if not os.environ.get(option.api_key_env):
        raise ValueError(f"Set {option.api_key_env} to use {option.label}.")
    model_class = getattr(importlib.import_module(option.module), option.class_name)
    return model_class(id=option.model_id, api_key=os.environ[option.api_key_env])
````

### `src/zerocode/ui/chat.py`

````python
import difflib
import json
import os
import uuid
from pathlib import Path

import streamlit as st

from zerocode.agent.agent import create_agent
from zerocode.agent.sandbox import run_python
from zerocode.agent.workspace import Workspace, WorkspaceError
from zerocode.model_config import available_models, default_model_key

st.set_page_config(page_title="ZeroCode", page_icon="⚡", layout="wide")


@st.cache_resource
def get_workspace(root: str) -> Workspace:
    return Workspace(Path(root))


@st.cache_resource
def get_agent(model_key: str, root: str):
    return create_agent(model_key, get_workspace(root))


def finish_or_pause(response, model_key: str, workspace_root: str) -> None:
    if response.is_paused:
        st.session_state.pending_run = response
        st.session_state.pending_model = model_key
        st.session_state.pending_root = workspace_root
    else:
        answer = response.content or "(The agent returned no text.)"
        st.session_state.messages.append({"role": "assistant", "content": answer})
        st.session_state.pending_run = None


root = str(Path(os.environ.get("ZEROCODE_WORKSPACE", "workspace")).resolve())
models = available_models()
if not models:
    st.error("Set a provider key first: GROQ_API_KEY or OPENAI_API_KEY.")
    st.stop()

if "messages" not in st.session_state:
    st.session_state.messages = []
if "pending_run" not in st.session_state:
    st.session_state.pending_run = None
if "conversation_id" not in st.session_state:
    st.session_state.conversation_id = uuid.uuid4().hex

with st.sidebar:
    st.header("Model")
    selected = st.selectbox(
        "Choose a provider/model",
        models,
        index=next(
            (i for i, option in enumerate(models)
             if option.key == default_model_key(models)),
            0,
        ),
        format_func=lambda option: option.label,
    )
    st.session_state.selected_model = selected.key
    st.session_state.workspace_root = root
    st.caption(f"Workspace: `{root}`")
    st.caption("Files are confined to this workspace. Agent writes and runs require approval.")

workspace = get_workspace(root)
agent = get_agent(selected.key, root)
st.title("⚡ ZeroCode")
chat_tab, ide_tab = st.tabs(["Agent", "Workspace IDE"])

with chat_tab:
    for message in st.session_state.messages:
        with st.chat_message(message["role"]):
            st.markdown(message["content"])

    pending = st.session_state.pending_run
    if pending is not None and pending.is_paused:
        st.warning("The agent needs approval before it can change or run workspace code.")
        pending_agent = get_agent(st.session_state.pending_model, st.session_state.pending_root)
        for index, requirement in enumerate(pending.active_requirements):
            execution = requirement.tool_execution
            st.markdown(f"**Approval required:** `{execution.tool_name}`")
            st.json(execution.tool_args)
            approve_col, reject_col = st.columns(2)
            if approve_col.button("Approve", key=f"approve_{pending.run_id}_{index}"):
                requirement.confirm()
            elif reject_col.button("Reject", key=f"reject_{pending.run_id}_{index}"):
                requirement.reject()
            else:
                continue

            # Resolve all pending tool requirements before resuming the Agno run.
            if pending.active_requirements:
                st.rerun()
            try:
                next_response = pending_agent.continue_run(
                    run_response=pending,
                    requirements=pending.requirements,
                )
                finish_or_pause(
                    next_response,
                    st.session_state.pending_model,
                    st.session_state.pending_root,
                )
            except Exception as exc:
                st.session_state.pending_run = None
                st.session_state.messages.append(
                    {"role": "assistant", "content": f"⚠️ Agent request failed: {exc}"}
                )
            st.rerun()

    if task := st.chat_input(
        "Tell me what to build or fix",
        disabled=st.session_state.pending_run is not None,
    ):
        st.session_state.messages.append({"role": "user", "content": task})
        with st.chat_message("user"):
            st.markdown(task)
        with st.chat_message("assistant"):
            with st.spinner(f"Working with {selected.label}…"):
                try:
                    response = agent.run(task, session_id=st.session_state.conversation_id)
                    finish_or_pause(response, selected.key, root)
                    if response.is_paused:
                        st.info("Review the requested action above to continue.")
                    else:
                        st.markdown(response.content or "(The agent returned no text.)")
                except Exception as exc:
                    message = f"⚠️ Agent request failed: {exc}"
                    st.session_state.messages.append({"role": "assistant", "content": message})
                    st.error(message)
        st.rerun()

with ide_tab:
    st.subheader("Workspace files")
    files = workspace.list_files()
    if not files:
        st.info("The workspace is empty. Create a file here or ask the agent to make one.")
    else:
        pending_selection = st.session_state.pop("pending_workspace_selection", None)
        if pending_selection in files:
            st.session_state["workspace_selected_file"] = pending_selection
        selected_file = st.selectbox("Open file", files, key="workspace_selected_file")
        editor_key = f"workspace_editor:{selected_file}"
        if st.session_state.get("workspace_reload_file") == selected_file:
            st.session_state.pop(editor_key, None)
            st.session_state.pop("workspace_reload_file", None)
        try:
            saved_content = workspace.read(selected_file)
        except WorkspaceError as exc:
            st.error(str(exc))
        else:
            if editor_key not in st.session_state:
                st.session_state[editor_key] = saved_content
            edited_content = st.text_area(
                "Editor",
                key=editor_key,
                height=480,
                help="Edit the selected workspace file. Save validates Python syntax and keeps undo history.",
            )
            unsaved = edited_content != saved_content
            if unsaved:
                st.caption("Unsaved changes")
                diff = difflib.unified_diff(
                    saved_content.splitlines(),
                    edited_content.splitlines(),
                    fromfile=f"{selected_file} (saved)",
                    tofile=f"{selected_file} (edited)",
                    lineterm="",
                )
                st.code("\n".join(diff) or "No textual changes.", language="diff")

            save_col, run_col, undo_col = st.columns(3)
            if save_col.button("Save", disabled=not unsaved, key="workspace_save"):
                try:
                    workspace.write(selected_file, edited_content)
                    st.success("Saved. The previous version is available with Undo.")
                    st.rerun()
                except WorkspaceError as exc:
                    st.error(str(exc))

            if run_col.button(
                "Run Python",
                disabled=unsaved or not selected_file.endswith(".py"),
                key="workspace_run",
            ):
                result = run_python(workspace.resolve(selected_file))
                (st.success if result.ok else st.error)(
                    "Script finished." if result.ok else "Script failed."
                )
                st.code(result.output or "(no output)")
                if result.timed_out:
                    st.warning("The script exceeded the 10-second timeout.")

            if undo_col.button("Undo", disabled=unsaved, key="workspace_undo"):
                try:
                    workspace.undo(selected_file)
                    st.session_state["workspace_reload_file"] = selected_file
                    st.rerun()
                except WorkspaceError as exc:
                    st.warning(str(exc))

    with st.expander("Create a file"):
        new_path = st.text_input("Workspace-relative path", key="new_workspace_path")
        new_content = st.text_area("Initial content", key="new_workspace_content", height=160)
        if st.button("Create file", key="workspace_create"):
            try:
                created = workspace.write(new_path, new_content)
                st.session_state["pending_workspace_selection"] = created
                st.success(f"Created {created}.")
                st.rerun()
            except WorkspaceError as exc:
                st.error(str(exc))
````

### `tests/adapters/test_chaos_mock.py`

````python
import pytest

from zerocode.adapters.chaos_mock import ChaosMockProvider
from zerocode.contracts.errors import ProviderDown, RateLimited
from zerocode.contracts.llm import LLMRequest

REQ = LLMRequest(prompt="hello world")


def test_healthy_provider_answers():
    p = ChaosMockProvider("m")
    r = p.complete(REQ)
    assert r.provider == "m" and r.tokens_used > 0


def test_down_switch_raises():
    p = ChaosMockProvider("m")
    p.down = True
    with pytest.raises(ProviderDown):
        p.complete(REQ)


def test_always_rate_limited():
    p = ChaosMockProvider("m", rate_limit_rate=1.0)
    with pytest.raises(RateLimited):
        p.complete(REQ)


def test_same_seed_same_failures():
    def run(seed):
        p = ChaosMockProvider("m", fail_rate=0.5, seed=seed)
        out = []
        for _ in range(20):
            try:
                p.complete(REQ)
                out.append(True)
            except ProviderDown:
                out.append(False)
        return out

    assert run(1) == run(1)
````

### `tests/agent/test_agent.py`

````python
from zerocode.agent.agent import create_agent, workspace_tools
from zerocode.agent.workspace import Workspace
from zerocode.model_config import available_models, default_model_key


def test_confirmed_agno_write_executes_and_is_recorded(tmp_path, monkeypatch):
    import json

    from agno.models.groq import Groq
    from agno.models.response import ModelResponse

    content = "print('approved')\n"
    responses = iter(
        [
            ModelResponse(
                tool_calls=[
                    {
                        "id": "write-approved",
                        "type": "function",
                        "function": {
                            "name": "write_file",
                            "arguments": json.dumps({"path": "approved.py", "content": content}),
                        },
                    }
                ]
            ),
            ModelResponse(content="Done."),
        ]
    )
    monkeypatch.setattr(Groq, "invoke", lambda self, *args, **kwargs: next(responses))
    monkeypatch.setenv("GROQ_API_KEY", "test-key")

    workspace = Workspace(tmp_path / "workspace")
    agent = create_agent("groq-qwen", workspace)
    paused = agent.run("Create approved.py")
    assert paused.is_paused
    assert len(paused.active_requirements) == 1
    paused.active_requirements[0].confirm()

    completed = agent.continue_run(run_response=paused)

    assert completed.content == "Done."
    assert workspace.read("approved.py") == content
    assert completed.tools[0].confirmed is True
    assert "Wrote approved.py" in completed.tools[0].result


def test_builtin_workspace_and_project_tools_keep_guarded_actions(tmp_path):
    workspace = Workspace(tmp_path / "workspace")
    tools = workspace_tools(workspace)
    builtin = tools[0]
    builtin_functions = builtin.functions
    custom_functions = {item.name: item for item in tools[1:]}

    assert set(builtin_functions) == {"read_file", "list_files", "search_content"}
    assert set(custom_functions) == {"write_file", "edit_file", "run_python", "undo_file"}
    assert builtin.root == workspace.root
    assert all(item.requires_confirmation for item in tools[1:])

    # Agno owns inspection; ZeroCode owns validated mutations and history.
    content = "print('hello from agno tools')\n"
    assert "Wrote hello.py" in custom_functions["write_file"].entrypoint(
        "hello.py", content
    )
    assert "Edited hello.py" in custom_functions["edit_file"].entrypoint(
        "hello.py", "hello", "hi"
    )
    assert workspace.read("hello.py") == "print('hi from agno tools')\n"
    assert "Restored hello.py" in custom_functions["undo_file"].entrypoint("hello.py")
    assert workspace.read("hello.py") == content
    assert "Restored hello.py" in custom_functions["undo_file"].entrypoint("hello.py")
    assert workspace.read("hello.py") == ""


def test_builtin_workspace_path_scope_and_custom_python_runner(tmp_path):
    workspace = Workspace(tmp_path / "workspace")
    tools = workspace_tools(workspace)
    builtin_functions = tools[0].functions
    custom_functions = {tool.name: tool for tool in tools[1:]}

    assert "escapes" in builtin_functions["read_file"].entrypoint("../outside.py").lower()
    assert "escapes the workspace" in custom_functions["run_python"].entrypoint("../outside.py")
    assert "escapes the workspace" in custom_functions["write_file"].entrypoint(
        "../outside.py", "print('no')"
    )


def test_model_picker_only_shows_providers_with_keys(monkeypatch):
    monkeypatch.delenv("GROQ_API_KEY", raising=False)
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)
    assert available_models() == ()

    monkeypatch.setenv("GROQ_API_KEY", "test-groq")
    assert [option.key for option in available_models()] == ["groq-qwen", "groq-gpt-oss"]
    assert default_model_key() == "groq-qwen"

    monkeypatch.setenv("OPENAI_API_KEY", "test-openai")
    assert [option.key for option in available_models()] == [
        "groq-qwen", "groq-gpt-oss", "openai-mini"
    ]


def test_agent_can_be_built_without_making_a_provider_call(tmp_path, monkeypatch):
    monkeypatch.setenv("GROQ_API_KEY", "test-key")
    agent = create_agent("groq-qwen", Workspace(tmp_path / "workspace"))
    assert agent.name == "ZeroCode"
    assert len(agent.tools) == 5
````

### `tests/agent/test_workspace.py`

````python
import pytest

from zerocode.agent.workspace import Workspace, WorkspaceError


def test_workspace_write_read_list_and_undo(tmp_path):
    workspace = Workspace(tmp_path / "workspace")

    assert workspace.list_files() == []
    assert workspace.write("nested/example.py", "print('first')\n") == "nested/example.py"
    assert workspace.read("nested/example.py") == "print('first')\n"
    assert workspace.list_files() == ["nested/example.py"]

    workspace.write("nested/example.py", "print('second')\n")
    workspace.undo("nested/example.py")
    assert workspace.read("nested/example.py") == "print('first')\n"


def test_workspace_rejects_paths_outside_root(tmp_path):
    workspace = Workspace(tmp_path / "workspace")

    with pytest.raises(WorkspaceError, match="escapes the workspace"):
        workspace.write("../outside.py", "print('no')")


def test_workspace_rejects_python_syntax_errors(tmp_path):
    workspace = Workspace(tmp_path / "workspace")

    with pytest.raises(WorkspaceError, match="syntax error"):
        workspace.write("broken.py", "def no():\n  return )\n")


def test_workspace_undo_without_prior_write_fails(tmp_path):
    workspace = Workspace(tmp_path / "workspace")

    with pytest.raises(WorkspaceError, match="nothing to undo"):
        workspace.undo("missing.py")
````

### `tests/core/test_doubly_linked_list.py`

````python
import random
from collections import OrderedDict

import pytest

from zerocode.core.lru_map import LRUMap


# ---------- Stage 1: construction ----------
def test_capacity_must_be_positive():
    with pytest.raises(ValueError):
        LRUMap(0)
    with pytest.raises(ValueError):
        LRUMap(-3)


def test_empty():
    c = LRUMap(2)
    assert len(c) == 0
    assert "a" not in c


# ---------- Stage 2: get / put, no eviction yet ----------
def test_put_get_basic():
    c = LRUMap(3)
    c.put("a", 1)
    c.put("b", 2)
    assert c.get("a") == 1
    assert c.get("b") == 2
    assert len(c) == 2
    assert "a" in c


def test_miss_returns_default():
    c = LRUMap(2)
    assert c.get("x") is None
    assert c.get("x", 9) == 9


def test_none_value_is_a_hit_not_a_miss():
    c = LRUMap(2)
    c.put("a", None)
    assert c.get("a", "MISS") is None
    assert "a" in c


def test_update_does_not_grow():
    c = LRUMap(3)
    c.put("a", 1)
    c.put("a", 5)
    assert len(c) == 1
    assert c.get("a") == 5


# ---------- Stage 3: eviction ----------
def test_evicts_least_recently_used():
    c = LRUMap(2)
    c.put("a", 1)
    c.put("b", 2)
    c.put("c", 3)                 # full -> evicts "a" (oldest)
    assert "a" not in c
    assert c.get("b") == 2 and c.get("c") == 3
    assert len(c) == 2


def test_get_refreshes_recency():
    c = LRUMap(2)
    c.put("a", 1)
    c.put("b", 2)
    c.get("a")                    # a is now newer than b
    c.put("c", 3)                 # evicts b, not a
    assert "b" not in c
    assert c.get("a") == 1


def test_update_refreshes_recency():
    c = LRUMap(2)
    c.put("a", 1)
    c.put("b", 2)
    c.put("a", 10)                # update counts as a use
    c.put("c", 3)                 # evicts b
    assert "b" not in c
    assert c.get("a") == 10


def test_contains_does_not_refresh_recency():
    c = LRUMap(2)
    c.put("a", 1)
    c.put("b", 2)
    assert "a" in c               # must NOT make a "recent"
    c.put("c", 3)                 # so a is still the oldest -> evicted
    assert "a" not in c


def test_capacity_one():
    c = LRUMap(1)
    c.put("a", 1)
    c.put("b", 2)
    assert "a" not in c
    assert c.get("b") == 2
    assert len(c) == 1


def test_evicted_key_can_be_reinserted():
    c = LRUMap(1)
    c.put("a", 1)
    c.put("b", 2)                 # evicts a
    c.put("a", 3)                 # evicts b; a must work like a brand new key
    assert c.get("a") == 3
    assert "b" not in c
    assert len(c) == 1


# ---------- Safety net: compare against Python's OrderedDict ----------
def test_random_ops_match_ordereddict():
    rng = random.Random(0)
    cap = 5
    c = LRUMap(cap)
    ref = OrderedDict()           # most recent at the END
    for _ in range(3000):
        k = rng.randrange(12)
        if rng.random() < 0.5:
            v = rng.randrange(1000)
            c.put(k, v)
            if k in ref:
                ref.move_to_end(k)
            ref[k] = v
            if len(ref) > cap:
                ref.popitem(last=False)
        else:
            got = c.get(k, "MISS")
            if k in ref:
                ref.move_to_end(k)
                assert got == ref[k]
            else:
                assert got == "MISS"
        assert len(c) == len(ref)
        for key in range(12):
            assert (key in c) == (key in ref)
````

### `tests/core/test_fnv_hash.py`

````python
from zerocode.core.fnv_hash import fnv1a_32


def test_known_vectors():
    # Published FNV-1a 32-bit reference values
    assert fnv1a_32("") == 0x811C9DC5
    assert fnv1a_32("a") == 0xE40C292C
    assert fnv1a_32("foobar") == 0xBF9CF968


def test_deterministic_and_in_range():
    for s in ["abc", "def foo(x):", "ممتاز", "🙂"]:
        h = fnv1a_32(s)
        assert h == fnv1a_32(s)
        assert 0 <= h <= 0xFFFFFFFF


def test_unicode_is_hashed_as_utf8_bytes():
    assert fnv1a_32("é") != fnv1a_32("e")


def test_reasonable_spread_over_buckets():
    m = 61                                   # prime bucket count
    counts = [0] * m
    n = 10_000
    for i in range(n):
        counts[fnv1a_32(f"key{i}") % m] += 1
    assert max(counts) < 3 * (n / m)         # loose bound: no bucket hoards keys
````

### `tests/core/test_lru_map.py`

````python
from zerocode.core.lru_map import LRUMap


def test_evicts_least_recently_used():
    c = LRUMap(2)
    c.put("a", 1)
    c.put("b", 2)
    c.get("a")            # "a" becomes newest, "b" is now oldest
    c.put("c", 3)         # evicts "b"
    assert "b" not in c
    assert c.get("a") == 1 and c.get("c") == 3
    assert len(c) == 2


def test_update_existing_key():
    c = LRUMap(2)
    c.put("a", 1)
    c.put("a", 99)
    assert len(c) == 1
    assert c.get("a") == 99
````

### `tests/gateway/test_circuit_breaker.py`

````python
from zerocode.gateway.circuit_breaker import CircuitBreaker, State


def test_trips_after_threshold():
    cb = CircuitBreaker(failure_threshold=3, recovery_timeout=30)
    for _ in range(2):
        cb.record_failure("p", now=0)
    assert cb.can_execute("p", now=1)
    cb.record_failure("p", now=1)
    assert cb.state("p") is State.OPEN
    assert not cb.can_execute("p", now=2)


def test_half_open_probe_succeeds():
    cb = CircuitBreaker(failure_threshold=1, recovery_timeout=30)
    cb.record_failure("p", now=0)
    assert not cb.can_execute("p", now=10)
    assert cb.can_execute("p", now=30)
    assert cb.state("p") is State.HALF_OPEN
    cb.record_success("p")
    assert cb.state("p") is State.CLOSED


def test_half_open_probe_fails_reopens():
    cb = CircuitBreaker(failure_threshold=1, recovery_timeout=30)
    cb.record_failure("p", now=0)
    assert cb.can_execute("p", now=30)
    cb.record_failure("p", now=30)
    assert cb.state("p") is State.OPEN
    assert not cb.can_execute("p", now=40)
    assert cb.can_execute("p", now=60)
    
````

### `tests/gateway/test_provider_selector.py`

````python
from zerocode.gateway.circuit_breaker import CircuitBreaker
from zerocode.gateway.provider_selector import rank_providers
from zerocode.gateway.quota_tracker import ProviderQuotaConfig, QuotaTracker


def setup(rpm=10, tpm=1000):
    cfg = ProviderQuotaConfig(rpm, tpm)
    q = QuotaTracker({"a": cfg, "b": cfg})
    cb = CircuitBreaker(failure_threshold=1, recovery_timeout=30)
    return q, cb


def test_ties_keep_chain_order():
    q, cb = setup()
    assert rank_providers(["a", "b"], q, cb, 10, now=0) == ["a", "b"]


def test_more_headroom_goes_first():
    q, cb = setup()
    q.record_usage("a", 500, now=0)
    assert rank_providers(["a", "b"], q, cb, 10, now=1) == ["b", "a"]


def test_open_breaker_is_skipped():
    q, cb = setup()
    cb.record_failure("a", now=0)
    assert rank_providers(["a", "b"], q, cb, 10, now=1) == ["b"]


def test_full_quota_is_skipped():
    q, cb = setup(rpm=1)
    q.record_usage("a", 1, now=0)
    assert rank_providers(["a", "b"], q, cb, 10, now=1) == ["b"]
````

### `tests/gateway/test_quota_tracker.py`

````python
import pytest

from zerocode.gateway.quota_tracker import ProviderQuotaConfig, QuotaTracker


def make(rpm=2, tpm=100):
    return QuotaTracker({"p": ProviderQuotaConfig(rpm_limit=rpm, tpm_limit=tpm)})


def test_token_limit():
    q = make()
    q.record_usage("p", 60, now=0)
    assert not q.can_send("p", 50, now=10)   # 60 + 50 > 100
    assert q.can_send("p", 40, now=10)       # 60 + 40 == 100, allowed


def test_request_limit():
    q = make(rpm=2, tpm=10_000)
    q.record_usage("p", 1, now=0)
    q.record_usage("p", 1, now=1)
    assert not q.can_send("p", 1, now=2)


def test_window_slides():
    q = make()
    q.record_usage("p", 60, now=0)
    assert not q.can_send("p", 50, now=59)   # still inside the window
    assert q.can_send("p", 100, now=61)      # event expired, tokens freed


def test_can_send_does_not_record():
    q = make(rpm=1)
    for _ in range(5):
        assert q.can_send("p", 1, now=0)


def test_rate_limited_cooldown():
    q = make()
    q.mark_rate_limited("p", retry_after_sec=30, now=10)
    assert not q.can_send("p", 1, now=25)
    assert q.can_send("p", 1, now=40)


def test_headroom_fresh_and_used():
    q = make(rpm=10, tpm=100)
    assert q.headroom_ratio("p", now=0) == pytest.approx(1.0)
    q.record_usage("p", 50, now=0)           # req 1/10 -> 0.9, tok 50/100 -> 0.5
    assert q.headroom_ratio("p", now=1) == pytest.approx(0.5)


def test_headroom_zero_in_cooldown():
    q = make()
    q.mark_rate_limited("p", 30, now=0)
    assert q.headroom_ratio("p", now=5) == 0.0
````

### `tests/gateway/test_request_queue.py`

````python
import pytest

from zerocode.contracts.llm import LLMRequest
from zerocode.gateway.request_queue import RequestQueue


def test_priority_order():
    q = RequestQueue()
    q.push(LLMRequest("low", priority=5))
    q.push(LLMRequest("urgent", priority=1))
    assert q.pop().prompt == "urgent"
    assert q.pop().prompt == "low"


def test_equal_priority_is_fifo():
    q = RequestQueue()
    for name in ["first", "second", "third"]:
        q.push(LLMRequest(name, priority=1))
    assert [q.pop().prompt for _ in range(3)] == ["first", "second", "third"]


def test_empty_pop_raises():
    with pytest.raises(IndexError):
        RequestQueue().pop()
````

### `tests/gateway/test_response_cache.py`

````python
from zerocode.contracts.llm import LLMRequest, LLMResponse
from zerocode.gateway.response_cache import ResponseCache

RESP = LLMResponse("hi", "p", 10)


def test_miss_then_hit():
    c = ResponseCache()
    req = LLMRequest("hello world")
    assert c.get(req) is None
    c.put(req, RESP)
    got = c.get(req)
    assert got is not None and got.text == "hi" and got.cached is True
    assert (c.hits, c.misses) == (1, 1)


def test_whitespace_is_normalized():
    c = ResponseCache()
    c.put(LLMRequest("hello   world\n"), RESP)
    assert c.get(LLMRequest("hello world")) is not None


def test_different_max_tokens_is_a_different_key():
    c = ResponseCache()
    c.put(LLMRequest("hi", max_tokens=100), RESP)
    assert c.get(LLMRequest("hi", max_tokens=200)) is None


def test_evicts_when_full():
    c = ResponseCache(capacity=1)
    c.put(LLMRequest("a"), RESP)
    c.put(LLMRequest("b"), RESP)
    assert c.get(LLMRequest("a")) is None
````

### `tests/gateway/test_token_estimator.py`

````python
from zerocode.contracts.llm import LLMRequest
from zerocode.gateway.token_estimator import estimate_request, estimate_tokens


def test_estimate_tokens():
    assert estimate_tokens("") == 1
    assert estimate_tokens("a" * 40) == 10


def test_estimate_request_includes_max_tokens():
    req = LLMRequest(prompt="a" * 40, max_tokens=100)
    assert estimate_request(req) == 110

    
````
