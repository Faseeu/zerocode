from openai import APIConnectionError, APIStatusError, OpenAI, RateLimitError

from ..contracts.errors import ProviderDown, ProviderError, RateLimited
from ..contracts.llm import LLMRequest, LLMResponse


class GroqProvider:
    name = "groq"

    def __init__(
        self,
        api_key: str,
        model: str = "openai/gpt-oss-20b",
        client: OpenAI | None = None,
    ) -> None:
        self._model = model
        # max_retries=0: the SDK retries silently by default, which would hide
        # failures from our circuit breaker. The gateway does the failover.
        self._client = client or OpenAI(
            api_key=api_key,
            base_url="https://api.groq.com/openai/v1",
            max_retries=0,
            timeout=30,
        )

    def complete(self, req: LLMRequest) -> LLMResponse:
        try:
            r = self._client.chat.completions.create(
                model=self._model,
                messages=[{"role": "user", "content": req.prompt}],
                max_tokens=req.max_tokens,
            )
        except RateLimitError as e:  # 429 (before APIStatusError, its parent)
            raw = e.response.headers.get("retry-after", "30")
            try:
                wait = float(raw)
            except ValueError:
                wait = 30.0
            raise RateLimited(wait) from e
        except APIConnectionError as e:  # timeout, network down
            raise ProviderDown(f"groq: {e}") from e
        except APIStatusError as e:
            if e.status_code >= 500:
                raise ProviderDown(f"groq: HTTP {e.status_code}") from e
            raise ProviderError(f"groq: HTTP {e.status_code}: {e.message}") from e

        text = r.choices[0].message.content or ""
        tokens = r.usage.total_tokens if r.usage else len(req.prompt) // 4 + 20
        return LLMResponse(text, self.name, tokens)
