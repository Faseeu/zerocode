"""Adapter from Agno Agent runs to the gateway provider contract."""

from ..contracts.errors import ProviderDown, RateLimited
from ..contracts.llm import LLMRequest, LLMResponse


def _rate_limit_delay(exc: Exception) -> float | None:
    response = getattr(exc, "response", None)
    status = (
        getattr(exc, "status_code", None)
        or getattr(exc, "code", None)
        or getattr(response, "status_code", None)
    )
    try:
        is_rate_limit = int(status) == 429
    except (TypeError, ValueError):
        is_rate_limit = type(exc).__name__ in {
            "RateLimitError", "ModelRateLimitError", "ResourceExhausted"
        }
    if not is_rate_limit:
        return None

    headers = getattr(response, "headers", None) or getattr(exc, "headers", None) or {}
    retry_after = headers.get("Retry-After") if hasattr(headers, "get") else None
    try:
        return max(0.0, float(retry_after)) if retry_after is not None else 30.0
    except (TypeError, ValueError):
        return 30.0


class AgnoProvider:
    def __init__(self, name: str, agent) -> None:
        self.name = name
        self.agent = agent

    def complete(self, req: LLMRequest) -> LLMResponse:
        try:
            run = self.agent.run(req.prompt)
        except Exception as exc:
            retry_after = _rate_limit_delay(exc)
            if retry_after is not None:
                raise RateLimited(retry_after) from exc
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
