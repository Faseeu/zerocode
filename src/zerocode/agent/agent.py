"""Agno agent setup and adapters for the shared workspace tools."""

from agno.agent import Agent
from agno.tools import tool

from ..model_config import create_model
from .workspace import Workspace, WorkspaceError

INSTRUCTIONS = """You are an autonomous coding assistant working in the supplied workspace.
Use the workspace tools to inspect, create, edit, run, and undo files as needed.
Keep changes focused, test them when useful, and report results accurately."""


def workspace_tools(workspace: Workspace) -> list:
    """Expose Workspace operations to the agent without duplicating their logic."""

    @tool
    def read_file(path: str) -> str:
        """Read a workspace file. Args: path, workspace-relative file path."""
        return _workspace_call(workspace.read, path)

    @tool
    def list_files(path: str = "") -> str:
        """List visible workspace files. Omit path; it is accepted for compatibility."""
        if path.strip():
            return "Error: list_files lists the whole workspace; omit the path argument."
        files = workspace.list_files()
        return "\n".join(files) if files else "Workspace is empty."

    @tool
    def search_content(query: str) -> str:
        """Search workspace text. Args: query, case-insensitive text to find."""
        matches = _workspace_call(workspace.search, query)
        return matches if isinstance(matches, str) else "\n".join(matches) or "No matches."

    @tool
    def write_file(path: str, content: str) -> str:
        """Create or replace a workspace file."""
        result = _workspace_call(workspace.write, path, content)
        return result if result.startswith("Error:") else f"Wrote {result}."

    @tool
    def edit_file(path: str, old_text: str, new_text: str, replace_all: bool = False) -> str:
        """Replace matching text; match must be unique unless replace_all is true."""
        result = _workspace_call(workspace.edit, path, old_text, new_text, replace_all)
        return result if isinstance(result, str) else f"Edited {path} ({result} replacement(s))."

    @tool
    def run_python(path: str) -> str:
        """Run a Python file from the workspace; execution has a 10-second timeout."""
        result = _workspace_call(workspace.run_python, path)
        if isinstance(result, str):
            return result
        return ("OK\n" if result.ok else "FAILED\n") + result.output

    @tool
    def undo_file(path: str) -> str:
        """Restore the previous saved version of a workspace file."""
        result = _workspace_call(workspace.undo, path)
        return result if isinstance(result, str) and result.startswith("Error:") else f"Restored {result}."

    return [read_file, list_files, search_content, write_file, edit_file, run_python, undo_file]


def _workspace_call(function, *args):
    try:
        return function(*args)
    except WorkspaceError as exc:
        return f"Error: {exc}"


def create_agent(model_key: str, workspace: Workspace) -> Agent:
    """Build the coding agent with one shared workspace instance."""
    return Agent(
        name="ZeroCode",
        model=create_model(model_key),
        tools=workspace_tools(workspace),
        instructions=INSTRUCTIONS,
        tool_call_limit=15,  # Bound autonomous tool loops and accidental quota burn.
        markdown=True,
        retries=0,
    )
