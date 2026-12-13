"""Keyboard-driven workspace and agent interface built with Textual."""

import argparse
import difflib
import os
from pathlib import Path

from textual import work
from textual.app import App, ComposeResult
from textual.containers import Horizontal, Vertical
from textual.widgets import (
    Button,
    Footer,
    Header,
    Input,
    Label,
    ListItem,
    ListView,
    RichLog,
    Select,
    Static,
    TabbedContent,
    TabPane,
    TextArea,
)

from .agent.sandbox import RunResult, run_python
from .agent.workspace import Workspace, WorkspaceError
from .app import build_gateway
from .contracts.llm import LLMRequest
from .model_config import available_models


class WorkspaceFile(ListItem):
    """List item that carries the workspace-relative path."""

    def __init__(self, path: str) -> None:
        self.path = path
        super().__init__(Label(path))


class ZeroCodeApp(App[None]):
    """A single-screen TUI for files, code, agent approvals, and process output."""

    TITLE = "ZeroCode"
    SUB_TITLE = "Workspace agent"
    BINDINGS = [
        ("ctrl+q", "quit", "Quit"),
        ("ctrl+s", "save_file", "Save"),
        ("ctrl+r", "run_file", "Run"),
        ("ctrl+z", "undo_file", "Undo"),
        ("ctrl+y", "redo_file", "Redo"),
        ("f5", "refresh_files", "Refresh files"),
    ]

    CSS = """
    Screen { background: #10131a; color: #f2f4f8; }
    Header { background: #142033; color: #e9f1ff; }
    Footer { background: #142033; }
    #workbench { height: 1fr; padding: 1; }
    #files-pane { width: 24%; border: round #334155; padding: 0 1; }
    #editor-pane { width: 48%; padding: 0 1; }
    #agent-pane { width: 28%; border: round #334155; padding: 0 1; }
    #file-list { height: 1fr; border: round #334155; }
    #work-tabs { height: 1fr; }
    #code-editor { height: 1fr; border: round #334155; }
    #diff-view, #timeline-view { height: 1fr; border: round #334155; padding: 1; overflow-y: auto; }
    #output-log { height: 1fr; border: round #334155; }
    #agent-log { height: 1fr; border: round #334155; }
    #agent-input { dock: bottom; }
    #approval-card { height: auto; border: round #f5a524; padding: 1; margin: 1 0; }
    #approval-preview { max-height: 12; overflow-y: auto; }
    #approval-actions { height: auto; }
    .toolbar { height: auto; align: left middle; }
    .toolbar Button { margin-right: 1; }
    .muted { color: #aeb8c7; }
    """

    def __init__(self, workspace_root: Path) -> None:
        super().__init__()
        self.workspace = Workspace(workspace_root)
        self.gateway, self.agents = build_gateway(self.workspace)
        self.model_options = available_models()
        self.selected_provider: str | None = None
        self.selected_file: str | None = None
        self.disk_snapshot = ""
        self.buffers: dict[str, str] = {}
        self.pending_run = None
        self.pending_provider: str | None = None
        self.pending_requirement = None
        self.agent_busy = False

    def compose(self) -> ComposeResult:
        yield Header()
        with Horizontal(id="workbench"):
            with Vertical(id="files-pane"):
                yield Label("WORKSPACE FILES", classes="muted")
                yield ListView(id="file-list")
                with Horizontal(classes="toolbar"):
                    yield Input(placeholder="new file path", id="new-file-path")
                    yield Button("New", id="new-file")
            with Vertical(id="editor-pane"):
                with Horizontal(classes="toolbar"):
                    yield Button("Save", id="save", variant="primary")
                    yield Button("Run", id="run", variant="success")
                    yield Button("Undo", id="undo")
                    yield Button("Redo", id="redo")
                    yield Button("Refresh", id="refresh")
                with TabbedContent(id="work-tabs"):
                    with TabPane("Editor", id="tab-editor"):
                        yield TextArea(id="code-editor", show_line_numbers=True, soft_wrap=False)
                    with TabPane("Diff", id="tab-diff"):
                        yield Static("Select a file to see its diff.", id="diff-view")
                    with TabPane("Output", id="tab-output"):
                        yield RichLog(id="output-log", wrap=True, markup=False)
                    with TabPane("Timeline", id="tab-timeline"):
                        yield Static("Select a file to inspect its history.", id="timeline-view")
            with Vertical(id="agent-pane"):
                yield Label("AGENT", classes="muted")
                yield Select(
                    [("Auto · gateway selects provider", ""),
                     *((option.label, option.key) for option in self.model_options)],
                    value="",
                    allow_blank=False,
                    id="model-select",
                )
                yield RichLog(id="agent-log", wrap=True, markup=False)
                with Vertical(id="approval-card"):
                    yield Static("No pending approval.", id="approval-text")
                    yield Static("", id="approval-preview")
                    with Horizontal(id="approval-actions"):
                        yield Button("Approve", id="approve", variant="success", disabled=True)
                        yield Button("Reject", id="reject", variant="error", disabled=True)
                with Horizontal(classes="toolbar"):
                    yield Input(placeholder="Ask about or change this workspace…", id="agent-input")
                    yield Button("Send", id="send", variant="primary")
        yield Footer()

    async def on_mount(self) -> None:
        self.query_one("#approval-card", Vertical).display = False
        await self.refresh_files()
        if not self.model_options:
            self.query_one("#agent-log", RichLog).write(
                "No model key found. File editing and local runs work; set GROQ_API_KEY or OPENAI_API_KEY for agent chat."
            )
            self.query_one("#agent-input", Input).disabled = True
            self.query_one("#send", Button).disabled = True
        self._refresh_timeline()

    async def refresh_files(self) -> None:
        """Rebuild the visible file list and preserve the active selection."""
        file_list = self.query_one("#file-list", ListView)
        await file_list.clear()
        paths = self.workspace.list_files()
        await file_list.extend(WorkspaceFile(path) for path in paths)
        if self.selected_file in paths:
            file_list.index = paths.index(self.selected_file)
        elif paths:
            self.load_file(paths[0])
            file_list.index = 0
        else:
            self.selected_file = None
            self.query_one("#code-editor", TextArea).load_text("")
            self.query_one("#diff-view", Static).update("No workspace file selected.")

    def on_list_view_selected(self, event: ListView.Selected) -> None:
        if isinstance(event.item, WorkspaceFile):
            self.load_file(event.item.path)

    def load_file(self, path: str) -> None:
        """Load a file while retaining any unsaved editor buffer per path."""
        if self.selected_file:
            self.buffers[self.selected_file] = self.query_one("#code-editor", TextArea).text
        self.selected_file = path
        try:
            on_disk = self.workspace.read(path)
        except WorkspaceError as exc:
            self._log_agent(f"Workspace error: {exc}")
            return
        self.disk_snapshot = on_disk
        content = self.buffers.get(path, on_disk)
        self.query_one("#code-editor", TextArea).load_text(content)
        self._refresh_diff()
        self._refresh_timeline()

    def on_text_area_changed(self, event: TextArea.Changed) -> None:
        if event.text_area.id == "code-editor":
            if self.selected_file:
                self.buffers[self.selected_file] = event.text_area.text
            self._refresh_diff()

    def _refresh_diff(self) -> None:
        if not self.selected_file:
            return
        current = self.query_one("#code-editor", TextArea).text
        diff = difflib.unified_diff(
            self.disk_snapshot.splitlines(),
            current.splitlines(),
            fromfile=f"{self.selected_file} (disk)",
            tofile=f"{self.selected_file} (editor)",
            lineterm="",
        )
        text = "\n".join(diff) or "No unsaved changes."
        self.query_one("#diff-view", Static).update(text)

    def _refresh_timeline(self) -> None:
        if not self.selected_file:
            return
        history, current_index = self.workspace.timeline_info(self.selected_file)
        lines = [f"Snapshots: {len(history)}   Current: {current_index + 1}"]
        for index, snapshot in enumerate(history):
            marker = "  < CURRENT" if index == current_index else ""
            preview = snapshot.strip().splitlines()
            first_line = preview[0][:72] if preview else "(empty file)"
            lines.append(f"{index + 1:>3}  {first_line}{marker}")
        self.query_one("#timeline-view", Static).update("\n".join(lines))

    def on_select_changed(self, event: Select.Changed) -> None:
        if event.select.id == "model-select":
            self.selected_provider = event.value or None

    def create_file(self) -> None:
        path = self.query_one("#new-file-path", Input).value.strip()
        if not path:
            self._log_agent("Enter a workspace-relative file path first.")
            return
        if path in self.workspace.list_files():
            self._log_agent(f"File already exists: {path}")
            return
        try:
            target = self.workspace.resolve(path)
            if target.exists():
                self._log_agent(f"File already exists: {path}")
                return
            saved = self.workspace.write(path, "")
        except WorkspaceError as exc:
            self._log_agent(f"Could not create file: {exc}")
            return
        self.query_one("#new-file-path", Input).value = ""
        self._log_agent(f"Created {saved}.")
        self.disk_snapshot = ""
        self.selected_file = saved
        self.buffers.pop(saved, None)
        self.load_file(saved)
        self._reload_file_list()

    def on_input_submitted(self, event: Input.Submitted) -> None:
        if event.input.id == "agent-input":
            self._send_prompt(event.value)

    def on_button_pressed(self, event: Button.Pressed) -> None:
        actions = {
            "send": lambda: self._send_prompt(self.query_one("#agent-input", Input).value),
            "save": self.save_file,
            "run": self.run_file,
            "undo": self.undo_file,
            "redo": self.redo_file,
            "refresh": self.action_refresh_files,
            "new-file": self.create_file,
            "approve": lambda: self._resolve_approval(True),
            "reject": lambda: self._resolve_approval(False),
        }
        action = actions.get(event.button.id or "")
        if action:
            action()

    def _send_prompt(self, prompt: str) -> None:
        prompt = prompt.strip()
        if not prompt:
            return
        if not self.model_options:
            self._log_agent("Configure a model API key to use agent chat.")
            return
        if self.agent_busy or self.pending_run is not None:
            self._log_agent("Finish the current run or approval before sending another prompt.")
            return
        self.query_one("#agent-input", Input).value = ""
        self._set_agent_busy(True)
        self._log_agent(f"YOU: {prompt}")
        self._log_agent("Agent is working…")
        self.request_agent(prompt, self.selected_provider)

    def _set_agent_busy(self, busy: bool) -> None:
        self.agent_busy = busy
        disabled = busy or self.pending_run is not None or not self.model_options
        self.query_one("#agent-input", Input).disabled = disabled
        self.query_one("#send", Button).disabled = disabled

    def _agent_failed(self, message: str) -> None:
        self._set_agent_busy(False)
        self._log_agent(f"Agent error: {message}")

    @work(thread=True, group="agent", exclusive=True)
    def request_agent(self, prompt: str, provider: str | None) -> None:
        try:
            response = self.gateway.complete(LLMRequest(prompt), only=provider)
        except Exception as exc:
            self.call_from_thread(self._agent_failed, str(exc))
            return
        self.call_from_thread(self._handle_response, response.raw, response.provider, response.tokens_used, response.cached)

    def _handle_response(self, run, provider: str, tokens: int, cached: bool = False) -> None:
        self._set_agent_busy(False)
        for tool_run in getattr(run, "tools", None) or []:
            self._log_agent(f"TOOL: {getattr(tool_run, 'tool_name', 'tool')}")
            self._log_agent(f"ARGS: {getattr(tool_run, 'tool_args', {})}")
            result = getattr(tool_run, "result", None)
            if result:
                self._log_agent(f"RESULT: {result}")
        self._refresh_external_file()
        if getattr(run, "is_paused", False):
            self.pending_run = run
            self.pending_provider = provider
            self._set_agent_busy(False)
            self._show_approval()
            return
        metrics = getattr(run, "metrics", None)
        if metrics:
            tokens = getattr(metrics, "total_tokens", tokens) or tokens
        text = getattr(run, "content", None) or "(The agent returned no text.)"
        self._log_agent(f"AGENT · {provider} · {tokens} tokens · cache hit: {'yes' if cached else 'no'}")
        self._log_agent(str(text))
        self._refresh_external_file()
        self._refresh_timeline()
        self._reload_file_list()

    def _show_approval(self) -> None:
        requirements = self.pending_run.active_requirements if self.pending_run else []
        if not requirements:
            self._continue_pending()
            return
        self.query_one("#approval-card", Vertical).display = True
        requirement = requirements[0]
        self.pending_requirement = requirement
        execution = requirement.tool_execution
        name = execution.tool_name
        args = execution.tool_args or {}
        text = f"APPROVAL REQUIRED · {name}\n{args}"
        self.query_one("#approval-text", Static).update(text)
        preview = self._file_diff_preview(name, args) if name in {"write_file", "edit_file"} else "No file diff for this action."
        self.query_one("#approval-preview", Static).update(preview)
        for button_id in ("approve", "reject"):
            self.query_one(f"#{button_id}", Button).disabled = False

    def _file_diff_preview(self, name: str, args: dict) -> str:
        path = str(args.get("path", ""))
        try:
            before = self.workspace.read(path) if path and self.workspace.resolve(path).is_file() else ""
        except WorkspaceError as exc:
            return f"Cannot preview {path}: {exc}"
        if name == "write_file":
            after = str(args.get("content", ""))
        else:
            old = str(args.get("old_str", ""))
            new = str(args.get("new_str", ""))
            replace_all = bool(args.get("replace_all", False))
            if not old:
                return "Preview unavailable: old_str cannot be empty."
            matches = before.count(old)
            if not matches:
                return f"Preview unavailable: text not found in {path}."
            if not replace_all and matches != 1:
                return f"Preview unavailable: found {matches} matches; the edit requires a unique match."
            after = before.replace(old, new) if replace_all else before.replace(old, new, 1)
        return "\n".join(
            difflib.unified_diff(
                before.splitlines(), after.splitlines(),
                fromfile=f"{path} (current)", tofile=f"{path} (proposed)", lineterm="",
            )
        ) or "No content changes."

    def _resolve_approval(self, approve: bool) -> None:
        requirement = self.pending_requirement
        if requirement is None:
            return
        if approve:
            requirement.confirm()
        else:
            requirement.reject()
        self.pending_requirement = None
        if self.pending_run and self.pending_run.active_requirements:
            self._show_approval()
            return
        for button_id in ("approve", "reject"):
            self.query_one(f"#{button_id}", Button).disabled = True
        self._continue_pending()

    def _continue_pending(self) -> None:
        if not self.pending_run or not self.pending_provider:
            return
        self._set_agent_busy(True)
        self._log_agent("Continuing approved agent run…")
        self.continue_agent(self.pending_run, self.pending_provider)

    @work(thread=True, group="agent", exclusive=True)
    def continue_agent(self, run, provider: str) -> None:
        try:
            continued = self.agents[provider].continue_run(
                run_response=run,
                requirements=run.requirements,
            )
        except Exception as exc:
            self.call_from_thread(self._clear_pending, f"Continuation failed: {exc}")
            return
        self.call_from_thread(self._clear_pending_state)
        metrics = getattr(continued, "metrics", None)
        tokens = getattr(metrics, "total_tokens", 0) if metrics else 0
        self.call_from_thread(self._handle_response, continued, provider, tokens, False)

    def _clear_pending(self, message: str) -> None:
        self._clear_pending_state()
        self._set_agent_busy(False)
        self._log_agent(message)

    def _clear_pending_state(self) -> None:
        self.pending_run = None
        self.pending_provider = None
        self.pending_requirement = None
        self.query_one("#approval-card", Vertical).display = False

    def save_file(self) -> None:
        if not self.selected_file:
            self._log_agent("Select a file before saving.")
            return
        try:
            saved = self.workspace.write(self.selected_file, self.query_one("#code-editor", TextArea).text)
        except WorkspaceError as exc:
            self._log_agent(f"Save refused: {exc}")
            return
        self.disk_snapshot = self.workspace.read(saved)
        self.buffers[saved] = self.disk_snapshot
        self._refresh_diff()
        self._refresh_timeline()
        self._log_agent(f"Saved {saved}.")
        self._reload_file_list()

    def run_file(self) -> None:
        if not self.selected_file or not self.selected_file.endswith(".py"):
            self._log_output("Select a Python file to run.")
            return
        source = self.query_one("#code-editor", TextArea).text
        if source != self.disk_snapshot:
            self._log_output("Save the editor contents before running.")
            return
        path = self.workspace.resolve(self.selected_file)
        self.query_one("#work-tabs", TabbedContent).active = "tab-output"
        self.query_one("#output-log", RichLog).clear()
        self._log_output(f"$ python {self.selected_file}")
        self.run_script(path)

    @work(thread=True, group="script", exclusive=True)
    def run_script(self, path: Path) -> None:
        try:
            result = run_python(
                path,
                on_output=lambda line: self.call_from_thread(self._log_output, line),
            )
        except Exception as exc:
            self.call_from_thread(self._log_output, f"Run failed: {exc}")
            return
        self.call_from_thread(self._finish_script, result)

    def _finish_script(self, result: RunResult) -> None:
        if result.timed_out:
            self._log_output("⚠ Process timed out.")
        elif result.ok:
            self._log_output("✓ Process finished.")
        else:
            self._log_output("✗ Process exited with an error.")

    def undo_file(self) -> None:
        if not self.selected_file:
            self._log_agent("Select a file before undoing.")
            return
        try:
            self.workspace.undo(self.selected_file)
            self._reload_selected_file()
            self._log_agent(f"Undid the latest change to {self.selected_file}.")
        except WorkspaceError as exc:
            self._log_agent(str(exc))

    def redo_file(self) -> None:
        if not self.selected_file:
            self._log_agent("Select a file before redoing.")
            return
        try:
            self.workspace.redo(self.selected_file)
            self._reload_selected_file()
            self._log_agent(f"Redid the next change to {self.selected_file}.")
        except WorkspaceError as exc:
            self._log_agent(str(exc))

    def _reload_selected_file(self) -> None:
        if self.selected_file:
            self.buffers.pop(self.selected_file, None)
            self.load_file(self.selected_file)
            self._refresh_timeline()
            self._reload_file_list()

    def _refresh_external_file(self) -> None:
        if not self.selected_file:
            return
        try:
            disk_text = self.workspace.read(self.selected_file)
        except WorkspaceError:
            return
        editor = self.query_one("#code-editor", TextArea)
        if disk_text != self.disk_snapshot:
            editor.load_text(disk_text)
            self.disk_snapshot = disk_text
            self.buffers[self.selected_file] = disk_text
            self._refresh_diff()

    def _reload_file_list(self) -> None:
        self.run_worker(self.refresh_files(), name="refresh-files")

    def action_refresh_files(self) -> None:
        self._reload_file_list()

    def action_save_file(self) -> None:
        self.save_file()

    def action_run_file(self) -> None:
        self.run_file()

    def action_undo_file(self) -> None:
        self.undo_file()

    def action_redo_file(self) -> None:
        self.redo_file()

    def _log_agent(self, message: str) -> None:
        self.query_one("#agent-log", RichLog).write(message)

    def _log_output(self, message: str) -> None:
        self.query_one("#output-log", RichLog).write(message)


def main() -> None:
    parser = argparse.ArgumentParser(prog="zerocode-tui")
    parser.add_argument(
        "--workspace",
        default=os.environ.get("ZEROCODE_WORKSPACE", "workspace"),
        help="workspace directory (defaults to ZEROCODE_WORKSPACE or ./workspace)",
    )
    args = parser.parse_args()
    ZeroCodeApp(Path(args.workspace).resolve()).run()


if __name__ == "__main__":
    main()
