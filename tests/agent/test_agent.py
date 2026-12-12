from collections import deque

from zerocode.agent.agent import CodingAgent
from zerocode.agent.workspace import Workspace
from zerocode.contracts.llm import LLMResponse


class ScriptedCompleter:
    def __init__(self, replies):
        self.replies = deque(replies)

    def complete(self, req):
        return LLMResponse(self.replies.popleft(), "test", 1)


def test_agent_writes_runs_and_finishes(tmp_path):
    code = "print('primes: 2, 3, 5, 7, 11, 13, 17, 19, 23, 29')\n"
    llm = ScriptedCompleter([
        f"TOOL: write_file\nPATH: primes.py\n```python\n{code}```",
        "TOOL: run_python\nPATH: primes.py",
        "TOOL: finish\n\n```\nPrinted the first ten primes.\n```",
    ])
    agent = CodingAgent(llm, Workspace(tmp_path / "workspace"))

    events = list(agent.run("Create and run a program that prints the first ten primes."))

    assert [event.kind for event in events] == [
        "tool", "result", "tool", "result", "final"
    ]
    assert "primes.py" in events[1].text
    assert "primes: 2, 3, 5, 7, 11, 13, 17, 19, 23, 29" in events[3].text
    assert "first ten primes" in events[4].text


def test_agent_reports_unparseable_reply_then_continues(tmp_path):
    llm = ScriptedCompleter([
        "I will do that.",
        "TOOL: finish\n\n```Done.```",
    ])
    agent = CodingAgent(llm, Workspace(tmp_path / "workspace"))

    events = list(agent.run("Do a task"))

    assert [event.kind for event in events] == ["error", "final"]
