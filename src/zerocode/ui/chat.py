import difflib
import json
import os
import uuid
from pathlib import Path

import streamlit as st

from zerocode.agent.sandbox import run_python
from zerocode.agent.workspace import Workspace, WorkspaceError
from zerocode.app import build_gateway
from zerocode.contracts.llm import LLMRequest
from zerocode.model_config import available_models

st.set_page_config(page_title="ZeroCode · AI workspace", page_icon="⚡", layout="wide")
st.markdown(
    """
    <style>
    .block-container { max-width: 1440px; padding-top: 1.4rem; }
    [data-testid="stAppViewContainer"] { background: #0b1020; color: #e5e7eb; }
    [data-testid="stSidebar"] { background: #10182a; border-right: 1px solid #26334a; }
    [data-testid="stChatMessage"] { border: 1px solid #26334a; border-radius: 14px; padding: .8rem 1rem; }
    .zc-subtitle { color: #9eacc4; margin-top: -.7rem; }
    .zc-chip { display: inline-block; color: #a7f3d0; background: #12312e; border: 1px solid #1d5a50;
               border-radius: 999px; padding: .2rem .65rem; font-size: .78rem; }
    </style>
    """,
    unsafe_allow_html=True,
)


@st.cache_resource
def get_workspace(root: str) -> Workspace:
    return Workspace(Path(root))


@st.cache_resource
def get_gateway(root: str):
    return build_gateway(get_workspace(root))


def finish_or_pause(response, workspace_root: str) -> None:
    run = response.raw
    if run.is_paused:
        st.session_state.pending_run = run
        st.session_state.pending_provider = response.provider
        st.session_state.pending_root = workspace_root
    else:
        answer = run.content or "(The agent returned no text.)"
        st.session_state.messages.append({"role": "assistant", "content": answer, "provider": response.provider})
        st.session_state.pending_run = None


root = str(Path(os.environ.get("ZEROCODE_WORKSPACE", "workspace")).resolve())
models = available_models()

if "messages" not in st.session_state:
    st.session_state.messages = []
if "pending_run" not in st.session_state:
    st.session_state.pending_run = None
if "conversation_id" not in st.session_state:
    st.session_state.conversation_id = uuid.uuid4().hex

with st.sidebar:
    st.header("Model")
    choices = [None, *models]
    selected = st.selectbox(
        "Choose a provider/model",
        choices,
        index=0,
        format_func=lambda option: "Auto (gateway picks best provider)" if option is None else option.label,
    )
    st.session_state.selected_model = selected.key if selected else None
    st.session_state.workspace_root = root
    if not models:
        st.warning("Add GROQ_API_KEY or OPENAI_API_KEY to enable agent chat; the workspace browser and runner remain available.")
    st.caption(f"Workspace: `{root}`")
    st.caption("Files are confined to this workspace. Agent writes and runs require approval.")

workspace = get_workspace(root)
gateway, agents = get_gateway(root)
with st.sidebar.expander("Gateway stats"):
    stats = gateway.stats()
    st.write(f"Cache hits: {stats['cache']['hits']} · misses: {stats['cache']['misses']}")
    st.write("Provider headroom")
    for provider, values in stats["providers"].items():
        st.caption(f"{provider}: {values['headroom']:.0%}")
st.title("⚡ ZeroCode")
st.markdown('<p class="zc-subtitle">Your AI coding agent, workspace files, and live run output in one place.</p>', unsafe_allow_html=True)
chat_tab, ide_tab = st.tabs(["✦ AI Agent", "⌘ Code & Workspace"])

with chat_tab:
    mode = selected.label if selected else "Auto · gateway routing"
    mode_col, clear_col = st.columns([5, 1])
    mode_col.caption(f"Model route: **{mode}**")
    if clear_col.button("New chat", disabled=st.session_state.pending_run is not None):
        st.session_state.messages = []
        st.session_state.conversation_id = uuid.uuid4().hex
        st.rerun()

    for message in st.session_state.messages:
        with st.chat_message(message["role"]):
            st.markdown(message["content"])
            if message["role"] == "assistant" and message.get("provider"):
                st.caption(f"served by {message['provider']}")

    pending = st.session_state.pending_run
    if pending is not None and pending.is_paused:
        st.warning("The agent needs approval before it can change or run workspace code.")
        pending_agent = agents[st.session_state.pending_provider]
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
                from zerocode.contracts.llm import LLMResponse
                finish_or_pause(
                    LLMResponse(
                        text=str(next_response.content or ""),
                        provider=st.session_state.pending_provider,
                        tokens_used=0,
                        raw=next_response,
                        cacheable=not (next_response.is_paused or bool(next_response.tools)),
                    ),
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
        disabled=st.session_state.pending_run is not None or not models,
    ):
        st.session_state.messages.append({"role": "user", "content": task})
        with st.chat_message("user"):
            st.markdown(task)
        with st.chat_message("assistant"):
            with st.spinner(f"Working with {selected.label if selected else 'gateway-selected provider'}…"):
                try:
                    response = gateway.complete(
                        LLMRequest(task),
                        only=selected.key if selected is not None else None,
                    )
                    finish_or_pause(response, root)
                    if response.raw.is_paused:
                        st.info("Review the requested action above to continue.")
                    else:
                        st.markdown(response.raw.content or "(The agent returned no text.)")
                        st.caption(f"served by {response.provider}")
                except Exception as exc:
                    message = f"⚠️ Agent request failed: {exc}"
                    st.session_state.messages.append({"role": "assistant", "content": message})
                    st.error(message)
        st.rerun()

with ide_tab:
    st.subheader("Workspace")
    st.caption("Browse and edit project files, then run a Python entry file and inspect its console output.")
    files = workspace.list_files()
    st.markdown(f'<span class="zc-chip">{len(files)} workspace file(s)</span>', unsafe_allow_html=True)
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
                "▶ Run selected Python file",
                disabled=unsaved or not selected_file.endswith(".py"),
                key="workspace_run",
                help="Runs the selected .py file with the workspace's 10-second timeout.",
            ):
                result = run_python(workspace.resolve(selected_file))
                st.session_state["workspace_run_output"] = {
                    "path": selected_file,
                    "ok": result.ok,
                    "output": result.output,
                    "timed_out": result.timed_out,
                }

            run_output = st.session_state.get("workspace_run_output")
            if run_output:
                st.markdown(f"#### Console · `{run_output['path']}`")
                (st.success if run_output["ok"] else st.error)(
                    "Process finished successfully." if run_output["ok"] else "Process exited with an error."
                )
                st.code(run_output["output"] or "(no output)", language="text")
                if run_output["timed_out"]:
                    st.warning("The process exceeded the 10-second timeout.")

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
