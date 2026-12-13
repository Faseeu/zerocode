"""Adapter from Agno Agent runs to the gateway provider contract."""

from ..contracts.errors import ProviderDown, RateLimited
from ..contracts.llm import LLMRequest, LLMResponse


class AgnoProvider:
    def __init__(self, name: str, agent) -> None:
        self.name = name
        self.agent = agent

    def complete(self, req: LLMRequest) -> LLMResponse:
        try:
            run = self.agent.run(req.prompt)
        except Exception as exc:
            if getattr(exc, "status_code", None) == 429 or type(exc).__name__ in {
                "RateLimitError", "ModelRateLimitError",
            }:
                raise RateLimited() from exc
            raise ProviderDown(str(exc)) from exc

        status = getattr(run, "status", None)
        status = getattr(status, "value", status)
        if str(status).lower() in {"error", "failed"}:
            message = getattr(run, "content", None) or "Agno agent run failed."
            raise ProviderDown(str(message))

        metrics = getattr(run, "metrics", None)
        tokens = getattr(metrics, "total_tokens", 0) if metrics is not None else 0
        if not tokens:
            tokens = len(req.prompt) // 4 + 20
        return LLMResponse(
            text=str(getattr(run, "content", "") or ""),
            provider=self.name,
            tokens_used=tokens,
            raw=run,
            cacheable=not (getattr(run, "is_paused", False) or bool(getattr(run, "tools", None))),
        )
