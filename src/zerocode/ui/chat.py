import json
import os
from pathlib import Path

import chainlit as cl

from zerocode.agent.agent import CodingAgent, Event
from zerocode.agent.workspace import Workspace
from zerocode.bootstrap import build_gateway
from zerocode.core.lru_map import LRUMap
from zerocode.gateway.gateway import Gateway

_AGENT_CACHE_KEY = "agent-components"
_agent_cache = LRUMap(1)


def get_agent() -> tuple[Gateway, Workspace, CodingAgent]:
    """Initialize the LLM-dependent parts only when a chat action needs them.

    Chainlit imports this module during startup. Building the gateway at import
    time previously raised SystemExit when GROQ_API_KEY was unset, preventing
    the UI server from starting at all.
    """
    cached = _agent_cache.get(_AGENT_CACHE_KEY)
    if cached is not None:
        return cached

    gateway = build_gateway()
    workspace = Workspace(Path(os.environ.get("ZEROCODE_WORKSPACE", "workspace")))
    components = (gateway, workspace, CodingAgent(gateway, workspace))
    _agent_cache.put(_AGENT_CACHE_KEY, components)
    return components


async def show(ev: Event) -> None:
    if ev.kind == "tool":
        code = f"\n```\n{ev.detail}\n```" if ev.detail else ""
        await cl.Message(content=f"🔧 **{ev.text}**{code}").send()
    elif ev.kind == "result":
        await cl.Message(content=f"```\n{ev.text}\n```").send()
    elif ev.kind == "final":
        await cl.Message(content=f"✅ {ev.text}").send()
    else:
        await cl.Message(content=f"⚠️ {ev.text}").send()


@cl.on_chat_start
async def start():
    workspace = Path(os.environ.get("ZEROCODE_WORKSPACE", "workspace"))
    await cl.Message(
        content=(
            f"**ZeroCode agent.** Workspace: `{workspace}`\n\n"
            "Tell me what to build or fix. Commands: `/files`, `/stats`."
        )
    ).send()


@cl.on_message
async def on_message(msg: cl.Message):
    text = msg.content.strip()
    try:
        gateway, workspace, agent = get_agent()
    except SystemExit as exc:
        await cl.Message(content=f"⚠️ {exc}").send()
        return

    if text == "/files":
        files = "\n".join(workspace.list_files()) or "(empty)"
        await cl.Message(content=f"```\n{files}\n```").send()
        return
    if text == "/stats":
        await cl.Message(
            content=f"```json\n{json.dumps(gateway.stats(), indent=2)}\n```"
        ).send()
        return

    events = agent.run(text)
    while True:  # next() blocks on the LLM, so run it in a thread
        ev = await cl.make_async(next)(events, None)
        if ev is None:
            break
        await show(ev)
