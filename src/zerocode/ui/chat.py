import os
from pathlib import Path

import streamlit as st

from zerocode.agent.agent import CodingAgent, Event
from zerocode.agent.workspace import Workspace, WorkspaceError
from zerocode.bootstrap import build_gateway

st.set_page_config(page_title="ZeroCode", page_icon="⚡", layout="wide")

if not os.environ.get("GROQ_API_KEY"):
    st.error("Set GROQ_API_KEY in the shell that launches Streamlit.")
    st.stop()


@st.cache_resource   # Streamlit reruns this script on every click; this keeps ONE gateway alive
def get_system():
    gw = build_gateway()
    ws = Workspace(Path(os.environ.get("ZEROCODE_WORKSPACE", "workspace")))
    return gw, ws, CodingAgent(gw, ws)


gw, ws, agent = get_system()


def fmt(ev: Event) -> str:
    if ev.kind == "tool":
        code = f"\n```\n{ev.detail}\n```" if ev.detail else ""
        return f"🔧 **{ev.text}**{code}"
    if ev.kind == "result":
        return f"```\n{ev.text}\n```"
    if ev.kind == "final":
        return f"✅ {ev.text}"
    return f"⚠️ {ev.text}"


# ---------- sidebar: files, undo, stats ----------
with st.sidebar:
    st.header("Workspace")
    st.caption(str(ws.root))
    files = ws.list_files()
    if files:
        pick = st.selectbox("File", files)
        st.code(ws.read(pick), language="python" if pick.endswith(".py") else None)
        if st.button("↩ Undo last write"):
            try:
                ws.undo(pick)
                st.rerun()
            except WorkspaceError as e:
                st.warning(str(e))
    else:
        st.caption("(empty)")
    st.header("Gateway stats")
    st.json(gw.stats())

# ---------- chat ----------
st.title("⚡ ZeroCode agent")
if "messages" not in st.session_state:
    st.session_state.messages = []

for m in st.session_state.messages:
    with st.chat_message(m["role"]):
        st.markdown(m["content"])

if task := st.chat_input("Tell me what to build or fix"):
    st.session_state.messages.append({"role": "user", "content": task})
    with st.chat_message("user"):
        st.markdown(task)
    with st.chat_message("assistant"):
        parts: list[str] = []
        with st.spinner("working..."):
            for ev in agent.run(task):
                parts.append(fmt(ev))
                st.markdown(parts[-1])       # shows each step as it happens
    st.session_state.messages.append({"role": "assistant", "content": "\n\n".join(parts)})
    st.rerun()                               # refreshes the sidebar (files, stats)
