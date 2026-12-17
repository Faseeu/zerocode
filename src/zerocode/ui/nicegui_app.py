import argparse
import difflib
import json
import os
from pathlib import Path

from nicegui import run, ui

from zerocode.agent.memory import ConversationMemory, PromptBuilder
from zerocode.agent.workspace import Workspace, WorkspaceError
from zerocode.app import build_gateway
from zerocode.contracts.llm import LLMRequest
from zerocode.model_config import available_models, default_model_key, provider_setup_message

STYLE_PATH = Path(__file__).with_name("style.css")
RUNTIMES: dict[str, tuple[Workspace, object]] = {}
_STYLE_REGISTERED = False

LANGUAGES = {
    ".py": "Python",
    ".js": "JavaScript",
    ".ts": "TypeScript",
    ".json": "JSON",
    ".md": "Markdown",
    ".css": "CSS",
    ".html": "HTML",
    ".sql": "SQL",
    ".yaml": "YAML",
    ".yml": "YAML",
    ".xml": "XML",
    ".toml": "TOML",
    ".sh": "Shell",
}


def workspace_root() -> str:
    return str(Path(os.environ.get("ZEROCODE_WORKSPACE", "workspace")).resolve())


def get_runtime(root: str) -> tuple[Workspace, object]:
    runtime = RUNTIMES.get(root)
    if runtime is None:
        workspace = Workspace(Path(root))
        gateway = build_gateway(workspace)
        runtime = RUNTIMES[root] = (workspace, gateway)
    return runtime


def language_for(path: str) -> str | None:
    return LANGUAGES.get(Path(path).suffix.lower())


def ensure_shared_style() -> None:
    global _STYLE_REGISTERED
    if _STYLE_REGISTERED or not STYLE_PATH.exists():
        return
    ui.add_css(STYLE_PATH, shared=True)
    _STYLE_REGISTERED = True


def summarize_tools(response_run) -> list[dict]:
    records = []
    for tool_run in getattr(response_run, "tools", None) or []:
        records.append(
            {
                "name": getattr(tool_run, "tool_name", "tool"),
                "args": getattr(tool_run, "tool_args", {}) or {},
                "result": getattr(tool_run, "result", ""),
            }
        )
    return records


class ZeroCodeUi:
    def __init__(self) -> None:
        self.root = workspace_root()
        self.workspace, self.gateway = get_runtime(self.root)
        self.models = tuple(
            option for option in available_models() if option.key in self.gateway.provider_names
        )
        self.model_options = {"": "Auto"}
        self.model_options.update({option.key: option.label for option in self.models})
        initial_model = default_model_key(self.models)
        self.selected_model = initial_model if initial_model in self.gateway.provider_names else ""

        self.messages: list[dict] = []
        self.memory = ConversationMemory()
        self.prompt_builder = PromptBuilder(self.memory)
        self.last_process_result: dict | None = None
        self.last_run_result: dict | None = None

        self.files: list[str] = []
        self.selected_file: str | None = None
        self.editor_texts: dict[str, str] = {}
        self.loaded_texts: dict[str, str] = {}
        self.external_changes: set[str] = set()
        self.active_tab = "editor"
        self.stats_snapshot = ""

        self.editor = None
        self.save_button = None
        self.unsaved_label = None
        self.run_button = None
        self.prompt_input = None
        self.send_button = None
        self.working_spinner = None
        self.chat_scroll = None
        self.busy = False
        self.running = False

        self.files = self.workspace.list_files()
        self.selected_file = self.files[0] if self.files else None
        if self.selected_file is not None:
            self.sync_file_state(self.selected_file)

        self.build()
        ui.timer(0.5, self.poll)

    def build(self) -> None:
        ui.dark_mode(True)
        ui.colors(primary="#5eead4", secondary="#38bdf8", dark="#0f172a", dark_page="#020617")
        ensure_shared_style()

        with ui.header(elevated=True).classes("items-center justify-between px-4 py-2 bg-slate-950/90 backdrop-blur border-b border-slate-800"):
            with ui.row().classes("items-center gap-2"):
                ui.icon("bolt").classes("text-2xl text-teal-300")
                ui.label("ZeroCode").classes("text-lg font-semibold tracking-tight")
                ui.label("workspace agent").classes("text-xs text-slate-400")
            ui.label(f"workspace · {self.root}").classes("text-xs font-mono text-slate-400")

        self.build_drawer()

        with ui.splitter(value=58).classes("w-full").style("height: calc(100vh - 64px)") as splitter:
            with splitter.before:
                self.workspace_panel()
            with splitter.after:
                self.build_chat()

    def build_drawer(self) -> None:
        with ui.left_drawer(value=True, bordered=True).classes("w-80"):
            with ui.row().classes("w-full items-center justify-between"):
                ui.label("Model").classes("text-[10px] uppercase tracking-wider text-slate-400")
                ui.button("Clear chat", icon="delete_sweep", on_click=self.clear_chat).props(
                    "flat dense no-caps size=sm"
                ).mark("clear-chat")
            ui.select(
                self.model_options,
                value=self.selected_model,
                on_change=self.handle_model_change,
            ).props("dense outlined").classes("w-full").mark("model-select")

            for label, reason in getattr(self.gateway, "skipped_models", []):
                ui.label(f"Skipped {label}: {reason}").classes("text-xs text-amber-400")
            if not self.gateway.provider_names:
                ui.label(provider_setup_message()).classes("text-xs text-amber-400")

            ui.separator()
            ui.label("Files").classes("text-sm font-semibold")
            self.file_list()

            with ui.expansion("Create a file", icon="note_add").classes("w-full"):
                new_path = ui.input("Workspace-relative path").props("dense outlined").classes("w-full").mark("new-file-path")
                new_content = ui.textarea("Initial content").props("dense outlined input-style='min-height: 6rem'").classes("w-full").mark("new-file-content")
                ui.button(
                    "Create file",
                    on_click=lambda: self.create_file(new_path, new_content),
                ).props("dense no-caps").mark("create-file")

            with ui.expansion("Gateway", icon="monitor_heart").classes("w-full"):
                self.gateway_panel()

    @ui.refreshable_method
    def file_list(self) -> None:
        if not self.files:
            ui.label("No workspace files yet.").classes("text-xs text-slate-500")
            return
        for path in self.files:
            active = path == self.selected_file
            button = ui.button(
                path,
                on_click=lambda p=path: self.select_file(p),
            ).props("flat dense no-caps align=left").classes("w-full font-mono text-xs")
            if active:
                button.classes("text-teal-300 bg-teal-500/10")
            else:
                button.classes("text-slate-300")
            button.mark("file-option")

    @ui.refreshable_method
    def gateway_panel(self) -> None:
        stats = self.gateway.stats()
        self.stats_snapshot = json.dumps(stats, sort_keys=True)
        with ui.row().classes("w-full gap-6"):
            with ui.column().classes("gap-0"):
                ui.label(str(stats["cache"]["hits"])).classes("text-xl font-semibold")
                ui.label("Cache hits").classes("text-[10px] uppercase text-slate-500")
            with ui.column().classes("gap-0"):
                ui.label(str(stats["cache"]["misses"])).classes("text-xl font-semibold")
                ui.label("Cache misses").classes("text-[10px] uppercase text-slate-500")
        for provider, values in stats["providers"].items():
            ratio = max(0.0, min(1.0, float(values["headroom"])))
            with ui.column().classes("w-full gap-1"):
                ui.label(provider).classes("text-xs font-mono")
                ui.linear_progress(
                    value=ratio,
                    show_value=False,
                    color="primary" if ratio > 0.25 else "warning",
                ).classes("w-full")
                ui.label(f"{ratio:.0%} headroom").classes("text-[10px] text-slate-500")

    @ui.refreshable_method
    def workspace_panel(self) -> None:
        self.save_button = None
        self.unsaved_label = None
        self.run_button = None
        with ui.tabs(
            value=self.active_tab,
            on_change=lambda event: setattr(self, "active_tab", event.value),
        ).classes("w-full") as tabs:
            ui.tab("editor", label="Editor", icon="edit")
            ui.tab("diff", label="Diff", icon="difference")
            ui.tab("output", label="Output", icon="terminal")
            ui.tab("timeline", label="Timeline", icon="history")
        with ui.tab_panels(tabs, value=self.active_tab).classes("w-full").style(
            "height: calc(100vh - 150px)"
        ):
            with ui.tab_panel("editor"):
                self.editor_panel()
            with ui.tab_panel("diff"):
                self.diff_panel()
            with ui.tab_panel("output"):
                self.output_panel()
            with ui.tab_panel("timeline"):
                self.timeline_panel()

    def editor_panel(self) -> None:
        selected = self.selected_file
        if selected is None:
            ui.label("Choose a file from the sidebar, or create one there.").classes(
                "text-sm text-slate-400"
            )
            return
        with ui.row().classes("w-full items-center justify-between"):
            ui.label(selected).classes("text-xs font-mono text-slate-400")
            with ui.row().classes("items-center gap-3"):
                self.unsaved_label = ui.label("").classes("text-xs text-amber-400")
                self.save_button = ui.button(
                    "Save file", icon="save", on_click=self.save_selected
                ).props("dense no-caps unelevated").mark("save-file")
        if selected in self.external_changes:
            with ui.row().classes(
                "w-full items-center justify-between rounded border border-amber-500/40 bg-amber-500/10 p-2"
            ):
                ui.label("This file changed on disk. Your unsaved edits are preserved.").classes(
                    "text-xs text-amber-300"
                )
                ui.button("Reload from disk", on_click=self.reload_selected).props(
                    "dense no-caps color=amber-7"
                ).mark("reload-from-disk")
        content = self.editor_texts.get(selected, "")
        self.editor = ui.codemirror(
            content,
            language=language_for(selected),
            theme="basicDark",
            on_change=self.handle_editor_change,
        ).classes("w-full").style("height: 58vh").mark("editor")
        self.update_editor_controls()

    @ui.refreshable_method
    def diff_panel(self) -> None:
        path = self.selected_file
        if path is None:
            ui.label("No file selected.").classes("text-sm text-slate-400")
            return
        disk = self.read_disk(path)
        editor_text = self.editor_texts.get(path, disk)
        if editor_text == disk:
            ui.label("No unsaved changes.").classes("text-sm text-slate-400")
            return
        diff = difflib.unified_diff(
            disk.splitlines(),
            editor_text.splitlines(),
            fromfile=f"{path} (disk)",
            tofile=f"{path} (editor)",
            lineterm="",
        )
        ui.code("\n".join(diff), language="diff").classes("w-full").style(
            "max-height: 58vh; overflow: auto"
        )

    @ui.refreshable_method
    def output_panel(self) -> None:
        path = self.selected_file
        ui.label("Run selected file").classes("text-sm font-semibold")
        ui.label("Python files run with the workspace's existing timeout-limited runner.").classes(
            "text-xs text-slate-500"
        )
        can_run = path is not None and path.endswith(".py") and not self.is_unsaved(path)
        self.run_button = ui.button(
            "▶ Run Python", on_click=self.run_selected_file
        ).props("dense no-caps").mark("run-selected-file")
        self.run_button.set_enabled(can_run)

        result = self.last_process_result
        if result:
            ui.label(f"Process · {result['path']}").classes("text-sm font-semibold")
            if result["timed_out"]:
                ui.label("Process timed out.").classes("text-xs text-amber-400")
            elif result["ok"]:
                ui.label("Process finished successfully.").classes("text-xs text-emerald-400")
            else:
                ui.label("Process exited with an error.").classes("text-xs text-red-400")
            ui.code(result["output"] or "(no output)", language="text").classes("w-full").style(
                "max-height: 30vh; overflow: auto"
            )

        last_run = self.last_run_result
        if last_run:
            ui.separator()
            ui.label("Latest agent run").classes("text-sm font-semibold")
            ui.label(
                f"served by {last_run['provider']} · {last_run['tokens']} tokens · "
                f"cache hit: {'yes' if last_run['cached'] else 'no'}"
            ).classes("text-xs text-slate-500")
            ui.markdown(last_run["text"]).classes("w-full text-sm")
            self.render_tool_steps(last_run["tools"])

    def timeline_panel(self) -> None:
        selected = self.selected_file
        if selected is None:
            ui.label("No file selected.").classes("text-sm text-slate-400")
            return
        history, current_index = self.workspace.timeline_info(selected)
        ui.label(f"{len(history)} snapshots · current {current_index + 1} of {len(history)}").classes(
            "text-xs text-slate-500"
        )
        with ui.row().classes("gap-2"):
            undo = ui.button(
                "Undo", icon="undo", on_click=lambda: self.restore_selected("undo")
            ).props("dense no-caps").mark("undo-file")
            undo.set_enabled(current_index > 0)
            redo = ui.button(
                "Redo", icon="redo", on_click=lambda: self.restore_selected("redo")
            ).props("dense no-caps").mark("redo-file")
            redo.set_enabled(current_index < len(history) - 1)
        for index, snapshot in enumerate(history):
            marker = " · current" if index == current_index else ""
            preview = "(file did not exist)" if snapshot is None else snapshot or "(empty file)"
            with ui.expansion(f"Snapshot {index + 1}{marker}", value=index == current_index).classes(
                "w-full"
            ):
                ui.code(preview, language=language_for(selected) or "text").classes("w-full").style(
                    "max-height: 16rem; overflow: auto"
                )

    def render_tool_steps(self, tools: list[dict]) -> None:
        for tool_run in tools:
            with ui.expansion(f"Tool · {tool_run['name']}", icon="build").classes("w-full"):
                ui.label("Arguments").classes("text-[10px] uppercase text-slate-500")
                ui.code(
                    json.dumps(tool_run["args"], indent=2, default=str), language="json"
                ).classes("w-full").style("max-height: 12rem; overflow: auto")
                if tool_run["result"]:
                    ui.label("Result").classes("text-[10px] uppercase text-slate-500")
                    ui.code(str(tool_run["result"]), language="text").classes("w-full").style(
                        "max-height: 16rem; overflow: auto"
                    )
            if tool_run["name"] == "run_python" and "timed out" in str(tool_run["result"]).lower():
                ui.label(str(tool_run["result"])).classes("text-xs text-amber-400")

    def build_chat(self) -> None:
        with ui.column().classes("w-full h-full gap-3 p-2"):
            ui.label("Agent").classes("text-sm font-semibold")
            with ui.scroll_area() as self.chat_scroll:
                self.chat_scroll.classes("w-full chat-scroll").style("height: calc(100vh - 220px)")
                self.chat_history()
            with ui.row().classes("w-full items-center gap-2"):
                self.prompt_input = ui.input(
                    placeholder="Ask ZeroCode to inspect or change your workspace…"
                ).props("dense outlined").classes("flex-1").mark("prompt-input")
                self.prompt_input.on("keydown.enter", self.send_prompt)
                self.send_button = ui.button(
                    "Send", icon="send", on_click=self.send_prompt
                ).props("dense no-caps unelevated").mark("send-prompt")
                self.working_spinner = ui.spinner(size="1.5rem", color="primary")
                self.working_spinner.set_visibility(False)
            if not self.models:
                self.prompt_input.set_enabled(False)
                self.send_button.set_enabled(False)

    @ui.refreshable_method
    def chat_history(self) -> None:
        if not self.messages:
            ui.label("Describe a change, ask a question, or request a test run.").classes(
                "text-sm text-slate-400"
            )
            return
        for message in self.messages:
            sent = message["role"] == "user"
            with ui.chat_message(name="You" if sent else "ZeroCode", sent=sent).classes("w-full"):
                ui.markdown(message["content"]).classes("w-full text-sm")
                if not sent and "provider" in message:
                    ui.label(
                        f"served by {message.get('provider', 'unknown')} · "
                        f"{message.get('tokens', 0)} tokens · "
                        f"cache hit: {'yes' if message.get('cached') else 'no'}"
                    ).classes("text-[10px] text-slate-500")
                    self.render_tool_steps(message.get("tools", []))

    def refresh_chat(self) -> None:
        self.chat_history.refresh()
        if self.chat_scroll is not None:
            self.chat_scroll.scroll_to(percent=100.0, duration=0.1)

    def handle_model_change(self, event) -> None:
        self.selected_model = event.value or ""

    def handle_editor_change(self, event) -> None:
        if self.selected_file is None:
            return
        self.editor_texts[self.selected_file] = event.value or ""
        self.update_editor_controls()
        self.diff_panel.refresh()

    def read_disk(self, path: str) -> str:
        try:
            return self.workspace.read(path)
        except WorkspaceError:
            return ""

    def is_unsaved(self, path: str) -> bool:
        return self.editor_texts.get(path, self.read_disk(path)) != self.read_disk(path)

    def update_editor_controls(self) -> None:
        path = self.selected_file
        if path is None:
            return
        unsaved = self.is_unsaved(path)
        if self.save_button is not None:
            self.save_button.set_enabled(unsaved)
        if self.unsaved_label is not None:
            self.unsaved_label.set_text("Unsaved changes" if unsaved else "")
        if self.run_button is not None:
            self.run_button.set_enabled(path.endswith(".py") and not unsaved)

    def sync_file_state(self, path: str) -> bool:
        disk = self.read_disk(path)
        loaded = self.loaded_texts.get(path)
        if path not in self.editor_texts or loaded is None:
            self.editor_texts[path] = disk
            self.loaded_texts[path] = disk
            self.external_changes.discard(path)
            return True
        if disk == loaded:
            if path in self.external_changes:
                self.external_changes.discard(path)
                return True
            return False
        if self.editor_texts[path] == loaded:
            self.editor_texts[path] = disk
            self.loaded_texts[path] = disk
            self.external_changes.discard(path)
            return True
        if path not in self.external_changes:
            self.external_changes.add(path)
            return True
        return False

    def sync_file_list(self) -> bool:
        files = self.workspace.list_files()
        if files == self.files:
            return False
        previous = self.selected_file
        self.files = files
        if self.selected_file not in files:
            self.selected_file = files[0] if files else None
        if self.selected_file is not None and self.selected_file != previous:
            self.sync_file_state(self.selected_file)
        return True

    def poll(self) -> None:
        changed = self.sync_file_list()
        if self.selected_file is not None and self.sync_file_state(self.selected_file):
            changed = True
        if changed:
            self.file_list.refresh()
            self.workspace_panel.refresh()
        snapshot = json.dumps(self.gateway.stats(), sort_keys=True)
        if snapshot != self.stats_snapshot:
            self.gateway_panel.refresh()

    def select_file(self, path: str) -> None:
        if path == self.selected_file:
            return
        self.selected_file = path
        self.sync_file_state(path)
        self.file_list.refresh()
        self.workspace_panel.refresh()

    def create_file(self, path_input, content_input) -> None:
        try:
            path = (path_input.value or "").strip()
            if not path:
                raise WorkspaceError("enter a workspace-relative path")
            if self.workspace.resolve(path).exists():
                raise WorkspaceError(f"file already exists: {path}")
            created = self.workspace.write(path, content_input.value or "")
        except WorkspaceError as exc:
            ui.notify(str(exc), type="negative")
            return
        path_input.value = ""
        content_input.value = ""
        self.selected_file = created
        self.sync_file_state(created)
        self.files = self.workspace.list_files()
        self.file_list.refresh()
        self.workspace_panel.refresh()

    def save_selected(self) -> None:
        path = self.selected_file
        if path is None:
            return
        content = self.editor_texts.get(path, "")
        try:
            self.workspace.write(path, content)
        except WorkspaceError as exc:
            ui.notify(str(exc), type="negative")
            return
        self.loaded_texts[path] = content
        self.external_changes.discard(path)
        self.workspace_panel.refresh()
        ui.notify(f"Saved {path}", type="positive")

    def reload_selected(self) -> None:
        path = self.selected_file
        if path is None:
            return
        content = self.read_disk(path)
        self.editor_texts[path] = content
        self.loaded_texts[path] = content
        self.external_changes.discard(path)
        self.workspace_panel.refresh()

    def restore_selected(self, direction: str) -> None:
        path = self.selected_file
        if path is None:
            return
        try:
            restored = (
                self.workspace.redo(path) if direction == "redo" else self.workspace.undo(path)
            )
        except WorkspaceError as exc:
            ui.notify(str(exc), type="negative")
            return
        content = self.read_disk(path)
        self.editor_texts[path] = content
        self.loaded_texts[path] = content
        self.external_changes.discard(path)
        self.workspace_panel.refresh()
        ui.notify(f"{'Redid' if direction == 'redo' else 'Undid'} {restored}", type="positive")

    async def run_selected_file(self) -> None:
        path = self.selected_file
        if path is None or self.running:
            return
        if not path.endswith(".py") or self.is_unsaved(path):
            return
        self.running = True
        if self.run_button is not None:
            self.run_button.set_enabled(False)
        try:
            result = await run.io_bound(self.workspace.run_python, path)
        except WorkspaceError as exc:
            ui.notify(str(exc), type="negative")
            self.running = False
            if self.run_button is not None:
                self.run_button.set_enabled(True)
            return
        self.running = False
        self.last_process_result = {
            "path": path,
            "ok": result.ok,
            "output": result.output,
            "timed_out": result.timed_out,
        }
        self.output_panel.refresh()
        self.update_editor_controls()

    def clear_chat(self) -> None:
        self.messages.clear()
        self.memory.clear()
        self.refresh_chat()

    def save_run(
        self,
        response_run,
        provider: str,
        tokens: int,
        cached: bool,
        response_text: str | None = None,
    ) -> None:
        tools = summarize_tools(response_run)
        text = response_text or getattr(response_run, "content", None) or "(The agent returned no text.)"
        self.last_run_result = {
            "text": text,
            "provider": provider,
            "tokens": tokens,
            "cached": cached,
            "tools": tools,
        }
        self.messages.append(
            {
                "role": "assistant",
                "content": text,
                "provider": provider,
                "tokens": tokens,
                "cached": cached,
                "tools": tools,
            }
        )

    async def send_prompt(self) -> None:
        if self.busy:
            return
        prompt = (self.prompt_input.value or "").strip()
        if not prompt:
            return
        if not self.gateway.provider_names:
            self.messages.append(
                {"role": "assistant", "content": "Configure a provider API key before sending prompts."}
            )
            self.refresh_chat()
            return
        self.busy = True
        self.prompt_input.value = ""
        self.prompt_input.set_enabled(False)
        self.send_button.set_enabled(False)
        self.working_spinner.set_visibility(True)
        self.messages.append({"role": "user", "content": prompt})
        self.refresh_chat()
        try:
            built_prompt = self.prompt_builder.build(
                prompt,
                files=self.workspace.list_files(),
                selected_file=self.selected_file,
            )
            request = LLMRequest(built_prompt, cache_key=prompt)
            response = await run.io_bound(
                self.gateway.complete, request, only=self.selected_model or None
            )
        except Exception as exc:
            self.messages.append({"role": "assistant", "content": f"Agent request failed: {exc}"})
            self.refresh_chat()
        else:
            self.memory.add("user", prompt)
            self.memory.add("assistant", response.text)
            self.save_run(
                response.raw,
                response.provider,
                response.tokens_used,
                response.cached,
                response.text,
            )
            self.refresh_chat()
            self.sync_file_list()
            if self.selected_file is not None:
                self.sync_file_state(self.selected_file)
            self.file_list.refresh()
            self.workspace_panel.refresh()
            self.gateway_panel.refresh()
        finally:
            self.busy = False
            self.working_spinner.set_visibility(False)
            enabled = bool(self.models)
            self.prompt_input.set_enabled(enabled)
            self.send_button.set_enabled(enabled)


def build_page() -> None:
    ZeroCodeUi()


def main() -> None:
    parser = argparse.ArgumentParser(
        prog="zerocode-ui", description="ZeroCode workspace and agent interface"
    )
    parser.add_argument(
        "--workspace",
        default=os.environ.get("ZEROCODE_WORKSPACE", "workspace"),
        help="workspace directory (defaults to ZEROCODE_WORKSPACE or ./workspace)",
    )
    parser.add_argument("--host", default=os.environ.get("ZEROCODE_HOST", "0.0.0.0"))
    parser.add_argument("--port", type=int, default=int(os.environ.get("ZEROCODE_PORT", "8080")))
    parser.add_argument("--no-browser", action="store_true", help="do not open a browser window")
    args = parser.parse_args()
    os.environ["ZEROCODE_WORKSPACE"] = str(Path(args.workspace).resolve())
    ui.run(
        build_page,
        host=args.host,
        port=args.port,
        title="ZeroCode",
        dark=True,
        reload=False,
        show=not args.no_browser,
    )


if __name__ == "__main__":
    main()
