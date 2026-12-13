"""Build the Agno coding agent with ZeroCode's guarded workspace actions."""

from agno.agent import Agent
from agno.tools import tool
from agno.tools.workspace import Workspace

from ..model_config import create_model
from .sandbox import run_python as execute_python
from .workspace import Workspace as ProjectWorkspace
from .workspace import WorkspaceError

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
    def edit_file(
        path: str, old_str: str, new_str: str, replace_all: bool = False
    ) -> str:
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
            after = (
                before.replace(old_str, new_str)
                if replace_all
                else before.replace(old_str, new_str, 1)
            )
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
        retries=0,
    )
