import json
import os
from pathlib import Path

import chainlit as cl

from zerocode.agent.agent import CodingAgent, Event
from zerocode.agent.workspace import Workspace
from zerocode.bootstrap import build_gateway

gw = build_gateway()
ws = Workspace(Path(os.environ.get("ZEROCODE_WORKSPACE", "workspace")))
agent = CodingAgent(gw, ws)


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
    await cl.Message(content=(
        f"**ZeroCode agent.** Workspace: `{ws.root}`\n\n"
        "Tell me what to build or fix. Commands: `/files`, `/stats`.")).send()


@cl.on_message
async def on_message(msg: cl.Message):
    text = msg.content.strip()
    if text == "/files":
        files = "\n".join(ws.list_files()) or "(empty)"
        await cl.Message(content=f"```\n{files}\n```").send()
        return
    if text == "/stats":
        await cl.Message(content=f"```json\n{json.dumps(gw.stats(), indent=2)}\n```").send()
        return
    events = agent.run(text)
    while True:   # next() blocks on the LLM, so run it in a thread
        ev = await cl.make_async(next)(events, None)
        if ev is None:
            break
        await show(ev)
