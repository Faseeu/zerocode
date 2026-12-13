"""ZeroCode's compact agent, editor, output, and timeline interface."""

import difflib
import os
import uuid
from pathlib import Path

import streamlit as st

from zerocode.agent.sandbox import run_python
from zerocode.agent.workspace import Workspace, WorkspaceError
from zerocode.app import build_gateway
from zerocode.contracts.llm import LLMRequest
from zerocode.model_config import available_models

st.set_page_config(page_title="ZeroCode", page_icon="⚡", layout="wide")

# Load the small, shared stylesheet once per page render.
style_path = Path(__file__).with_name("style.css")
st.markdown(f"<style>{style_path.read_text()}</style>", unsafe_allow_html=True)


@st.cache_resource
def get_workspace(root: str) -> Workspace:
    """Reuse one workspace so its undo/redo timelines survive UI reruns."""
    return Workspace(Path(root))


@st.cache_resource
def get_gateway(root: str):
    """Reuse the gateway and its agents for this workspace."""
    return build_gateway(get_workspace(root))


def summarize_tools(run) -> list[dict]:
    """Copy Agno tool executions into simple display-safe records."""
    records = []
    for tool_run in getattr(run, "tools", None) or []:
        records.append(
            {
                "name": getattr(tool_run, "tool_name", "tool"),
                "args": getattr(tool_run, "tool_args", {}) or {},
                "result": getattr(tool_run, "result", ""),
                "paused": bool(getattr(tool_run, "is_paused", False)),
            }
        )
    return records


def render_tool_steps(tools: list[dict]) -> None:
    """Show completed or paused calls as expandable agent steps."""
    for index, tool_run in enumerate(tools):
        state = "running" if tool_run["paused"] else "complete"
        with st.status(f"Tool · {tool_run['name']}", state=state, expanded=False):
            st.caption("Arguments")
            st.json(tool_run["args"], expanded=False)
            if tool_run["result"]:
                st.caption("Result")
                st.write(tool_run["result"])


def proposed_file_diff(workspace: Workspace, tool_name: str, args: dict) -> str:
    """Preview a write/edit using the same replacement rules as the tools."""
    path = str(args.get("path", ""))
    try:
        before = workspace.read(path) if path and workspace.resolve(path).is_file() else ""
    except WorkspaceError as exc:
        return f"Cannot preview {path}: {exc}"

    if tool_name == "write_file":
        after = str(args.get("content", ""))
    elif tool_name == "edit_file":
        old = str(args.get("old_str", ""))
        new = str(args.get("new_str", ""))
        replace_all = bool(args.get("replace_all", False))
        if not old:
            return "Preview unavailable: old_str cannot be empty."
        matches = before.count(old)
        if not matches:
            return f"Preview unavailable: text not found in {path}."
        if not replace_all and matches != 1:
            return f"Preview unavailable: found {matches} matches in {path}; replacement needs a unique match."
        after = before.replace(old, new) if replace_all else before.replace(old, new, 1)
    else:
        return "No file diff for this tool."

    lines = difflib.unified_diff(
        before.splitlines(),
        after.splitlines(),
        fromfile=f"{path or 'file'} (current)",
        tofile=f"{path or 'file'} (proposed)",
        lineterm="",
    )
    return "\n".join(lines) or "No content changes."


def save_run(run, provider: str, tokens: int, cached: bool, root: str) -> None:
    """Save run metadata and either queue approval or add a finished reply."""
    tools = summarize_tools(run)
    st.session_state.last_run_result = {
        "run": run,
        "text": getattr(run, "content", None) or "(The agent returned no text.)",
        "provider": provider,
        "tokens": tokens,
        "cached": cached,
        "tools": tools,
    }
    if getattr(run, "is_paused", False):
        st.session_state.pending_run = run
        st.session_state.pending_provider = provider
        st.session_state.pending_root = root
        st.session_state.pending_tokens = tokens
        st.session_state.pending_cached = cached
    else:
        st.session_state.messages.append(
            {
                "role": "assistant",
                "content": st.session_state.last_run_result["text"],
                "provider": provider,
                "tokens": tokens,
                "cached": cached,
                "tools": tools,
            }
        )
        st.session_state.pending_run = None


root = str(Path(os.environ.get("ZEROCODE_WORKSPACE", "workspace")).resolve())
workspace = get_workspace(root)
gateway, agents = get_gateway(root)
models = available_models()
files = workspace.list_files()

# Keep the selected path valid when files are removed or the workspace changes.
if st.session_state.get("workspace_selected_file") not in files:
    st.session_state.workspace_selected_file = files[0] if files else None

if "messages" not in st.session_state:
    st.session_state.messages = []
if "pending_run" not in st.session_state:
    st.session_state.pending_run = None
if "conversation_id" not in st.session_state:
    st.session_state.conversation_id = uuid.uuid4().hex

with st.sidebar:
    st.header("ZeroCode")
    choices = [None, *models]
    selected_model = st.selectbox(
        "Model",
        choices,
        index=0,
        format_func=lambda option: "Auto" if option is None else option.label,
        key="model_choice",
    )
    st.caption(f"Workspace · `{root}`")
    if not models:
        st.warning("Set GROQ_API_KEY or OPENAI_API_KEY to enable agent chat.")

    st.subheader("Files")
    if not files:
        st.caption("No workspace files yet.")
    for rel_path in files:
        active = rel_path == st.session_state.workspace_selected_file
        if st.button(
            rel_path,
            key=f"workspace_file_{rel_path}",
            type="primary" if active else "secondary",
            use_container_width=True,
        ):
            st.session_state.workspace_selected_file = rel_path
            st.rerun()

    with st.expander("Gateway", expanded=False):
        stats = gateway.stats()
        hit_col, miss_col = st.columns(2)
        hit_col.metric("Cache hits", stats["cache"]["hits"])
        miss_col.metric("Cache misses", stats["cache"]["misses"])
        for provider, values in stats["providers"].items():
            ratio = max(0.0, min(1.0, float(values["headroom"])))
            st.progress(ratio, text=f"{provider} · {ratio:.0%} headroom")

st.title("ZeroCode")
left, right = st.columns([3, 2])

with left:
    editor_tab, diff_tab, output_tab, timeline_tab = st.tabs(
        ["Editor", "Diff", "Output", "Timeline"]
    )
    selected_file = st.session_state.workspace_selected_file

    if selected_file is None:
        with editor_tab:
            st.info("Choose a file from the sidebar, or create one below.")
            with st.expander("Create a file"):
                new_path = st.text_input("Workspace-relative path", key="new_workspace_path")
                new_content = st.text_area("Initial content", key="new_workspace_content", height=180)
                if st.button("Create file", key="workspace_create"):
                    try:
                        created = workspace.write(new_path, new_content)
                        st.session_state.workspace_selected_file = created
                        st.rerun()
                    except WorkspaceError as exc:
                        st.error(str(exc))

    if selected_file is not None:
        editor_key = f"workspace_editor:{selected_file}"
        disk_key = f"workspace_disk:{selected_file}"
        try:
            saved_content = workspace.read(selected_file)
        except WorkspaceError as exc:
            saved_content = ""
            st.error(str(exc))
        loaded_disk = st.session_state.get(disk_key)
        editor_content = st.session_state.get(editor_key)
        if editor_content is None or loaded_disk is None:
            st.session_state[editor_key] = saved_content
            st.session_state[disk_key] = saved_content
        elif loaded_disk != saved_content:
            # If another tool changed the file, replace a stale editor buffer.
            if editor_content != saved_content:
                st.session_state[editor_key] = saved_content
            st.session_state[disk_key] = saved_content

        editor_content = st.session_state.get(editor_key, saved_content)
        unsaved = editor_content != saved_content
        with editor_tab:
            st.caption(selected_file)
            edited_content = st.text_area(
                "Source",
                key=editor_key,
                height=520,
                label_visibility="collapsed",
                help="Changes are checked before saving to the workspace.",
            )
            if st.button("Save file", type="primary", disabled=edited_content == saved_content):
                try:
                    workspace.write(selected_file, edited_content)
                    st.session_state[disk_key] = edited_content
                    st.rerun()
                except WorkspaceError as exc:
                    st.error(str(exc))

        with diff_tab:
            current_edit = st.session_state.get(editor_key, saved_content)
            if current_edit == saved_content:
                st.caption("No unsaved changes.")
            else:
                diff = difflib.unified_diff(
                    saved_content.splitlines(),
                    current_edit.splitlines(),
                    fromfile=f"{selected_file} (disk)",
                    tofile=f"{selected_file} (editor)",
                    lineterm="",
                )
                st.code("\n".join(diff), language="diff", line_numbers=True)

        with output_tab:
            st.subheader("Run selected file")
            st.caption("Python files run with the workspace's existing timeout-limited runner.")
            can_run = selected_file.endswith(".py") and not unsaved
            if st.button("▶ Run Python", disabled=not can_run, key="run_selected_file"):
                result = run_python(workspace.resolve(selected_file))
                st.session_state.last_process_result = {
                    "path": selected_file,
                    "ok": result.ok,
                    "output": result.output,
                    "timed_out": result.timed_out,
                }
            process_result = st.session_state.get("last_process_result")
            if process_result:
                st.markdown(f"#### Process · `{process_result['path']}`")
                if process_result["timed_out"]:
                    st.warning("Process timed out.")
                elif process_result["ok"]:
                    st.success("Process finished successfully.")
                else:
                    st.error("Process exited with an error.")
                st.code(process_result["output"] or "(no output)", language="text")
            last_run = st.session_state.get("last_run_result")
            if last_run:
                st.divider()
                st.subheader("Latest agent run")
                st.caption(
                    f"served by {last_run['provider']} · {last_run['tokens']} tokens · "
                    f"cache hit: {'yes' if last_run['cached'] else 'no'}"
                )
                st.write(last_run["text"])
                render_tool_steps(last_run["tools"])
                for tool_run in last_run["tools"]:
                    if tool_run["name"] == "run_python" and "timed out" in str(tool_run["result"]).lower():
                        st.warning(str(tool_run["result"]))

        with timeline_tab:
            history, current_index = workspace.timeline_info(selected_file)
            st.caption(f"{len(history)} snapshots · current {current_index + 1} of {len(history)}")
            undo_col, redo_col = st.columns(2)
            if undo_col.button("Undo", disabled=current_index <= 0, key="timeline_undo"):
                try:
                    workspace.undo(selected_file)
                    st.session_state.pop(editor_key, None)
                    st.rerun()
                except WorkspaceError as exc:
                    st.error(str(exc))
            if redo_col.button("Redo", disabled=current_index >= len(history) - 1, key="timeline_redo"):
                try:
                    workspace.redo(selected_file)
                    st.session_state.pop(editor_key, None)
                    st.rerun()
                except WorkspaceError as exc:
                    st.error(str(exc))
            for index, snapshot in enumerate(history):
                marker = " · current" if index == current_index else ""
                with st.expander(f"Snapshot {index + 1}{marker}", expanded=index == current_index):
                    st.code(snapshot or "(empty file)", language="python")

with right:
    st.markdown("### Agent")
    with st.container(border=True, height=560):
        if not st.session_state.messages and st.session_state.pending_run is None:
            st.info("Describe a change, ask a question, or request a test run.")
        for message in st.session_state.messages:
            with st.chat_message(message["role"]):
                st.markdown(message["content"])
                if message["role"] == "assistant":
                    st.caption(
                        f"served by {message.get('provider', 'unknown')} · "
                        f"{message.get('tokens', 0)} tokens · "
                        f"cache hit: {'yes' if message.get('cached') else 'no'}"
                    )
                    render_tool_steps(message.get("tools", []))

        pending = st.session_state.pending_run
        if pending is not None and getattr(pending, "is_paused", False):
            st.warning("Review each requested change below before the agent continues.")
            pending_agent = agents[st.session_state.pending_provider]
            for index, requirement in enumerate(pending.active_requirements):
                execution = requirement.tool_execution
                with st.container(border=True):
                    st.markdown(f"**Approval required · `{execution.tool_name}`**")
                    args = execution.tool_args or {}
                    st.json(args, expanded=False)
                    if execution.tool_name in {"write_file", "edit_file"}:
                        preview = proposed_file_diff(workspace, execution.tool_name, args)
                        st.code(preview, language="diff", line_numbers=True)
                    approve_col, reject_col = st.columns(2)
                    approve = approve_col.button(
                        "Approve", key=f"approve_{pending.run_id}_{index}", type="primary"
                    )
                    reject = reject_col.button(
                        "Reject", key=f"reject_{pending.run_id}_{index}", type="secondary"
                    )
                if not approve and not reject:
                    continue
                if approve:
                    requirement.confirm()
                else:
                    requirement.reject()

                # Resolve every active requirement before resuming the Agno run.
                if pending.active_requirements:
                    st.rerun()
                try:
                    continued = pending_agent.continue_run(
                        run_response=pending,
                        requirements=pending.requirements,
                    )
                    metrics = getattr(continued, "metrics", None)
                    tokens = getattr(metrics, "total_tokens", 0) if metrics else 0
                    save_run(
                        continued,
                        st.session_state.pending_provider,
                        tokens,
                        st.session_state.pending_cached,
                        st.session_state.pending_root,
                    )
                except Exception as exc:
                    st.session_state.pending_run = None
                    st.session_state.messages.append(
                        {"role": "assistant", "content": f"Agent request failed: {exc}"}
                    )
                st.rerun()

    prompt = st.chat_input(
        "Ask ZeroCode to inspect or change your workspace…",
        key="agent_prompt",
        disabled=st.session_state.pending_run is not None or not models,
    )
    if prompt:
        st.session_state.messages.append({"role": "user", "content": prompt})
        try:
            response = gateway.complete(
                LLMRequest(prompt),
                only=selected_model.key if selected_model is not None else None,
            )
            run = response.raw
            tokens = response.tokens_used
            save_run(run, response.provider, tokens, response.cached, root)
        except Exception as exc:
            st.session_state.messages.append(
                {"role": "assistant", "content": f"Agent request failed: {exc}"}
            )
        st.rerun()
