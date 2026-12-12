import tempfile
import threading
import time
import uuid
from pathlib import Path

from fastapi import FastAPI, HTTPException
from fastapi.responses import HTMLResponse
from pydantic import BaseModel

from ..agent.healer import heal
from ..bootstrap import build_gateway
from ..contracts.errors import AllProvidersFailed
from ..contracts.llm import LLMRequest
from ..core.lru_map import LRUMap
from ..gateway.gateway import Gateway


class Message(BaseModel):
    role: str
    content: str


class HealRequest(BaseModel):
    code: str


class ChatRequest(BaseModel):
    messages: list[Message]
    model: str | None = None  # accepted and ignored: the gateway picks the provider
    max_tokens: int = 256
    stream: bool = False


def to_prompt(messages: list[Message]) -> str:
    if len(messages) == 1:
        return messages[0].content
    return "\n".join(f"{m.role}: {m.content}" for m in messages)


def create_app(gateway: Gateway | None = None) -> FastAPI:
    gw = gateway or build_gateway()
    lock = threading.Lock()  # the gateway's structures are not thread-safe
    app = FastAPI(title="ZeroCode gateway")
    sessions = LRUMap(20)  # your LRU map keeps only the 20 newest heal sessions

    class _LockedCompleter:  # the healer calls the gateway, which isn't thread-safe
        def complete(self, req):
            with lock:
                return gw.complete(req)

    def _state(sid, tl, **extra):
        return {
            "id": sid,
            "code": tl.current(),
            "can_undo": tl.can_undo(),
            "can_redo": tl.can_redo(),
            "versions": len(tl.history()),
            **extra,
        }

    @app.get("/", response_class=HTMLResponse)
    def index():
        return (Path(__file__).parent / "index.html").read_text()

    @app.post("/heal")
    def heal_code(body: HealRequest):
        with tempfile.TemporaryDirectory() as d:
            f = Path(d) / "snippet.py"
            f.write_text(body.code)
            result = heal(f, _LockedCompleter())
        sid = uuid.uuid4().hex[:8]
        sessions.put(sid, result)
        return _state(
            sid,
            result.timeline,
            fixed=result.fixed,
            attempts=result.attempts,
            output=result.output,
        )

    @app.post("/heal/{sid}/{action}")
    def heal_step(sid: str, action: str):
        result = sessions.get(sid)
        if result is None or action not in ("undo", "redo"):
            raise HTTPException(404, "unknown session or action")
        getattr(result.timeline, action)()
        return _state(sid, result.timeline)

    @app.get("/stats")
    def stats():
        with lock:
            return gw.stats()

    @app.post("/v1/chat/completions")
    def chat(body: ChatRequest):
        if body.stream:
            raise HTTPException(400, "streaming is not supported")
        if not body.messages:
            raise HTTPException(400, "messages is empty")
        req = LLMRequest(to_prompt(body.messages), max_tokens=body.max_tokens)
        try:
            with lock:
                r = gw.complete(req)
        except AllProvidersFailed as e:
            raise HTTPException(503, str(e))
        return {
            "id": f"chatcmpl-{uuid.uuid4().hex[:12]}",
            "object": "chat.completion",
            "created": int(time.time()),
            "model": r.provider,
            "choices": [
                {
                    "index": 0,
                    "finish_reason": "stop",
                    "message": {"role": "assistant", "content": r.text},
                }
            ],
            "usage": {"total_tokens": r.tokens_used},
            "zerocode": {"provider": r.provider, "cached": r.cached},
        }

    @app.get("/stats")
    def stats():
        with lock:
            now = gw.clock.now()
            return {
                "events": {
                    k: gw.telemetry.count(k)
                    for k in (
                        "success",
                        "cache_hit",
                        "failure",
                        "rate_limited",
                        "all_failed",
                    )
                },
                "cache": {"hits": gw.cache.hits, "misses": gw.cache.misses},
                "providers": {
                    n: {
                        "breaker": gw.breaker.state(n).value,
                        "headroom": round(gw.quota.headroom_ratio(n, now), 2),
                    }
                    for n in gw.provider_names
                },
            }

    return app
