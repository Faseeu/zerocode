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
