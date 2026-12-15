"""Simple Rich-based interactive workspace and agent terminal interface."""

import argparse
import os
from collections.abc import Callable
from pathlib import Path

from rich.console import Console
from rich.markdown import Markdown
from rich.panel import Panel
from rich.table import Table
from rich.text import Text

from .agent.memory import ConversationMemory, PromptBuilder
from .agent.task import Task, TaskStatus
from .agent.workspace import Workspace, WorkspaceError
from .app import build_gateway
from .contracts.llm import LLMRequest, LLMResponse
from .model_config import available_models, default_model_key, provider_setup_message


def _is_transient_provider_error(error: Exception) -> bool:
    """Only retry against another model for common temporary provider limits/outages."""
    chain: list[str] = []
    current: BaseException | None = error
    while current is not None:
        chain.append(str(current).lower())
        current = current.__cause__ or current.__context__
    message = " ".join(chain)
    transient_markers = (
        "503", "unavailable", "429", "rate limit", "rate limited",
        "temporarily unavailable",
    )
    return any(marker in message for marker in transient_markers)


class RichTerminal:
    """Command loop for workspace operations, agent chat, and sequential tasks."""

    def __init__(
        self,
        workspace_root: Path,
        *,
        console: Console | None = None,
        input_fn: Callable[[str], str] = input,
    ) -> None:
        self.console = console or Console()
        self.input = input_fn
        self.workspace = Workspace(workspace_root)
        self.gateway = build_gateway(self.workspace)
        self.models = tuple(option for option in available_models() if option.key in self.gateway.provider_names)
        initial_model = default_model_key(self.models)
        self.provider: str | None = initial_model if initial_model in self.gateway.provider_names else None
        self.tasks: list[Task] = []
        self._next_task_id = 1
        self.last_agent_error: str | None = None
        self.memory = ConversationMemory()
        self.prompt_builder = PromptBuilder(self.memory)

    def run(self) -> None:
        self.console.print(Panel.fit(
            "[bold cyan]ZeroCode[/bold cyan] · workspace agent\n"
            "Type a prompt to chat, or [bold]/help[/bold] for workspace and task commands.",
            border_style="cyan",
        ))
        for label, reason in self.gateway.skipped_models:
            self.console.print(Text(f"Skipped {label}: {reason}", style="yellow"))
        if not self.gateway.provider_names:
            self.console.print(Text(provider_setup_message() + " Local workspace commands remain available.", style="yellow"))
        while True:
            try:
                command = self.input("zerocode> ").strip()
            except (EOFError, KeyboardInterrupt):
                self.console.print("Goodbye.")
                return
            if not command:
                continue
            if not self.execute(command):
                return

    def execute(self, command: str) -> bool:
        """Execute a slash command or send ordinary text as an agent prompt."""
        name, _, argument = command.partition(" ")
        argument = argument.strip()
        if not name.startswith("/"):
            self.ask_agent(command)
            return True
        actions = {
            "/help": self.show_help,
            "/files": self.list_files,
            "/open": lambda: self.show_file(argument),
            "/new": lambda: self.new_file(argument),
            "/write": lambda: self.write_file(argument),
            "/run": lambda: self.run_file(argument),
            "/undo": lambda: self.restore_file(argument, redo=False),
            "/redo": lambda: self.restore_file(argument, redo=True),
            "/model": self.choose_model,
            "/clear": self.clear_memory,
            "/task": lambda: self.task_command(argument),
            "/tasks": self.list_tasks,
            "/quit": lambda: False,
            "/exit": lambda: False,
        }
        action = actions.get(name.lower())
        if action is None:
            message = Text("Unknown command: ", style="yellow")
            message.append(name)
            message.append(". Try /help.")
            self.console.print(message)
            return True
        result = action()
        return result if isinstance(result, bool) else True

    def show_help(self) -> None:
        table = Table(title="Commands", show_header=True, header_style="bold cyan")
        table.add_column("Command", style="bold")
        table.add_column("What it does")
        for command, description in (
            ("/files", "List workspace files"),
            ("/open PATH", "Display a file"),
            ("/new PATH", "Create an empty file"),
            ("/write PATH", "Replace a file's contents; finish with a line containing .done"),
            ("/run PATH.py", "Run a workspace Python file"),
            ("/undo PATH · /redo PATH", "Restore file history"),
            ("/model", "Choose an available model, or use automatic routing"),
            ("/clear", "Clear short-term chat memory"),
            ("/task add PROMPT", "Queue a task; repeat to add more"),
            ("/tasks", "Show queued tasks"),
            ("/task run", "Run queued tasks sequentially"),
            ("/task clear", "Clear queued tasks"),
            ("/quit", "Exit"),
        ):
            table.add_row(command, description)
        self.console.print(table)
        self.console.print("Any text that is not a slash command is sent to the agent.")

    def list_files(self) -> None:
        files = self.workspace.list_files()
        if not files:
            self.console.print("[dim]Workspace is empty.[/]")
            return
        table = Table(title="Workspace files", show_header=False)
        for path in files:
            table.add_row(Text(path))
        self.console.print(table)

    def show_file(self, path: str) -> None:
        try:
            content = self.workspace.read(path)
        except WorkspaceError as exc:
            self.console.print(Text(str(exc), style="red"))
            return
        self.console.print(Panel(Text(content or "(empty file)"), title=Text(path), border_style="blue"))

    def new_file(self, path: str) -> None:
        if not path:
            self.console.print("Usage: /new PATH")
            return
        try:
            target = self.workspace.resolve(path)
            if target.exists():
                self.console.print(Text(f"Already exists: {path}", style="yellow"))
                return
            self.workspace.write(path, "")
            self.console.print(Text(f"Created {path}", style="green"))
        except WorkspaceError as exc:
            self.console.print(Text(str(exc), style="red"))

    def write_file(self, path: str) -> None:
        if not path:
            self.console.print("Usage: /write PATH")
            return
        self.console.print("Enter file content; finish with a line containing .done")
        lines = []
        while True:
            try:
                line = self.input("")
            except (EOFError, KeyboardInterrupt):
                self.console.print("[yellow]Write cancelled.[/]")
                return
            if line == ".done":
                break
            lines.append(line)
        try:
            self.workspace.write(path, "\n".join(lines) + ("\n" if lines else ""))
            self.console.print(Text(f"Saved {path}", style="green"))
        except WorkspaceError as exc:
            self.console.print(Text(str(exc), style="red"))

    def run_file(self, path: str) -> None:
        if not path:
            self.console.print("Usage: /run PATH.py")
            return
        try:
            result = self.workspace.run_python(
                path,
                on_output=lambda line: self.console.print(Text(line)),
            )
        except WorkspaceError as exc:
            self.console.print(Text(str(exc), style="red"))
            return
        if result.timed_out:
            self.console.print("[yellow]Process timed out.[/]")
        elif result.ok:
            self.console.print("[green]Process finished.[/]")
        else:
            self.console.print("[red]Process failed.[/]")

    def restore_file(self, path: str, *, redo: bool) -> None:
        if not path:
            self.console.print("Usage: /redo PATH" if redo else "Usage: /undo PATH")
            return
        try:
            restored = self.workspace.redo(path) if redo else self.workspace.undo(path)
            self.console.print(Text(f"{'Redid' if redo else 'Undid'} {restored}", style="green"))
        except WorkspaceError as exc:
            self.console.print(Text(str(exc), style="yellow"))

    def choose_model(self) -> bool | None:
        if not self.models:
            self.console.print("[yellow]No models available; configure a provider API key first.[/]")
            return
        table = Table(title="Available models")
        table.add_column("#", style="bold")
        table.add_column("Model")
        for index, model in enumerate(self.models, 1):
            table.add_row(str(index), model.label)
        self.console.print(table)
        self.console.print("Enter a number, or 0 for automatic routing.")
        try:
            choice = self.input("model> ").strip()
            if choice.startswith("/"):
                self.console.print("[dim]Model selection cancelled.[/]")
                return self.execute(choice)
            index = int(choice)
            if not 0 <= index <= len(self.models):
                self.console.print("[yellow]Selection out of range.[/]")
                return
            self.provider = self.models[index - 1].key if index else None
            self.console.print("[green]Model selection updated.[/]")
        except (ValueError, EOFError, KeyboardInterrupt):
            self.console.print("[yellow]Enter a model number, or use a slash command to cancel.[/]")

    def clear_memory(self) -> None:
        self.memory.clear()
        self.console.print("[green]Chat memory cleared.[/]")

    def task_command(self, argument: str) -> bool | None:
        operation, _, prompt = argument.partition(" ")
        operation, prompt = operation.lower(), prompt.strip()
        if operation == "add" and prompt:
            task = Task(self._next_task_id, prompt)
            self._next_task_id += 1
            self.tasks.append(task)
            self.console.print(f"[green]Queued task #{task.id}.[/]")
        elif operation == "run":
            self.run_tasks()
        elif operation == "clear":
            count = len(self.tasks)
            self.tasks.clear()
            self.console.print(f"Cleared {count} queued task(s).")
        else:
            self.console.print("Usage: /task add PROMPT | /task run | /task clear")
        return None

    def list_tasks(self) -> None:
        if not self.tasks:
            self.console.print("[dim]No queued tasks.[/]")
            return
        table = Table(title="Tasks")
        table.add_column("ID", style="bold")
        table.add_column("Status")
        table.add_column("Prompt")
        for task in self.tasks:
            table.add_row(str(task.id), task.status.value, Text(task.prompt))
        self.console.print(table)

    def run_tasks(self) -> None:
        runnable = [
            task for task in self.tasks
            if task.status in (TaskStatus.QUEUED, TaskStatus.FAILED)
        ]
        if not runnable:
            self.console.print("[dim]No queued or failed tasks to run.[/]")
            return
        for index, task in enumerate(runnable, 1):
            self.console.print(Panel(Text(task.prompt), title=Text(f"Task {index}/{len(runnable)} · #{task.id}"), border_style="cyan"))
            task.status = TaskStatus.RUNNING
            task.error = None
            # Do not mix one queued task's context into the next task's prompt.
            response = self.ask_agent(task.prompt, include_history=False)
            if response is None:
                task.status = TaskStatus.FAILED
                task.error = self.last_agent_error
                remaining = sum(item.status == TaskStatus.QUEUED for item in self.tasks)
                self.console.print(Text(f"Task #{task.id} failed; {remaining} task(s) remain queued.", style="yellow"))
                break
            task.status = TaskStatus.RESPONDED
            task.result = response.text
            self.console.print(Text(
                f"Task #{task.id} received a response; review it to confirm the task is done.",
                style="green",
            ))

    def ask_agent(self, prompt: str, include_history: bool = True) -> LLMResponse | None:
        self.last_agent_error = None
        if not self.gateway.provider_names:
            self.last_agent_error = "Configure a provider API key before sending prompts."
            self.console.print(Text(self.last_agent_error, style="yellow"))
            return None
        try:
            builder = self.prompt_builder
            if not include_history:
                builder = PromptBuilder(ConversationMemory())
            built_prompt = builder.build(prompt, files=self.workspace.list_files())
            request = LLMRequest(built_prompt)
            try:
                response = self.gateway.complete(request, only=self.provider)
            except Exception as selected_error:
                if (
                    self.provider is None
                    or len(self.gateway.provider_names) < 2
                    or not _is_transient_provider_error(selected_error)
                ):
                    raise
                self.console.print(Text(
                    f"{self.provider} is temporarily unavailable; trying other configured models.",
                    style="yellow",
                ))
                try:
                    response = self.gateway.complete(request, exclude={self.provider})
                except Exception as fallback_error:
                    raise fallback_error from selected_error
        except Exception as exc:
            self.last_agent_error = str(exc)
            self.console.print(Panel(Text(self.last_agent_error), title="Agent error", border_style="red"))
            return None
        self.memory.add("user", prompt)
        self.memory.add("assistant", response.text)
        self.console.print(Panel(Markdown(response.text or "(The agent returned no text.)"), title=Text(f"{response.provider} · {response.tokens_used} tokens"), border_style="green"))
        if response.raw is not None:
            for call in getattr(response.raw, "tools", None) or []:
                name = getattr(call, "tool_name", "tool")
                result = getattr(call, "result", None)
                message = Text("tool ", style="cyan")
                message.append(str(name))
                if result:
                    message.append(f" → {result}")
                self.console.print(message)
        return response


def main() -> None:
    parser = argparse.ArgumentParser(prog="zerocode-tui", description="Rich interactive terminal workspace and agent")
    parser.add_argument("--workspace", default=os.environ.get("ZEROCODE_WORKSPACE", "workspace"), help="workspace directory (defaults to ZEROCODE_WORKSPACE or ./workspace)")
    args = parser.parse_args()
    RichTerminal(Path(args.workspace).resolve()).run()


if __name__ == "__main__":
    main()
