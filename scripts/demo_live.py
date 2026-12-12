import os

from zerocode.adapters.groq_provider import GroqProvider
from zerocode.contracts.llm import LLMRequest
from zerocode.gateway.gateway import Gateway
from zerocode.gateway.quota_tracker import ProviderQuotaConfig

key = os.environ.get("GROQ_API_KEY")
if not key:
    raise SystemExit("Set GROQ_API_KEY first.")

# Placeholder limits, NOT Groq's real ones. Check your Groq dashboard and adjust.
gw = Gateway([GroqProvider(key)], {"groq": ProviderQuotaConfig(rpm_limit=20, tpm_limit=6000)})

for prompt in ["Say hi in 5 words.", "What is a linked list? One sentence.",
               "Say hi in 5 words."]:            # the 3rd repeats the 1st -> cache hit
    r = gw.complete(LLMRequest(prompt, max_tokens=60))
    print(f"[{r.provider}] cached={r.cached} tokens={r.tokens_used} | {r.text[:70]}")

print({k: gw.telemetry.count(k) for k in ("success", "cache_hit", "failure", "rate_limited")})
