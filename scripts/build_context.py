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
