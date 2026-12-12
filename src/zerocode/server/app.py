import threading
import time
import uuid

from fastapi import FastAPI, HTTPException
from pydantic import BaseModel

from ..bootstrap import build_gateway
from ..contracts.errors import AllProvidersFailed
from ..contracts.llm import LLMRequest
from ..gateway.gateway import Gateway


class Message(BaseModel):
    role: str
    content: str


class ChatRequest(BaseModel):
    messages: list[Message]
    model: str | None = None      # accepted and ignored: the gateway picks the provider
    max_tokens: int = 256
    stream: bool = False


def to_prompt(messages: list[Message]) -> str:
    if len(messages) == 1:
        return messages[0].content
    return "\n".join(f"{m.role}: {m.content}" for m in messages)


def create_app(gateway: Gateway | None = None) -> FastAPI:
    gw = gateway or build_gateway()
    lock = threading.Lock()   # the gateway's structures are not thread-safe
    app = FastAPI(title="ZeroCode gateway")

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
            "choices": [{"index": 0, "finish_reason": "stop",
                         "message": {"role": "assistant", "content": r.text}}],
            "usage": {"total_tokens": r.tokens_used},
            "zerocode": {"provider": r.provider, "cached": r.cached},
        }

    @app.get("/stats")
    def stats():
        with lock:
            now = gw.clock.now()
            return {
                "events": {k: gw.telemetry.count(k) for k in
                           ("success", "cache_hit", "failure", "rate_limited", "all_failed")},
                "cache": {"hits": gw.cache.hits, "misses": gw.cache.misses},
                "providers": {
                    n: {"breaker": gw.breaker.state(n).value,
                        "headroom": round(gw.quota.headroom_ratio(n, now), 2)}
                    for n in gw.provider_names
                },
            }

    return app
