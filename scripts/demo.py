"""Run the gateway with deterministic in-process mock providers."""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from zerocode.adapters.chaos_mock import ChaosMockProvider
from zerocode.contracts.llm import LLMRequest
from zerocode.gateway.gateway import Gateway
from zerocode.gateway.quota_tracker import ProviderQuotaConfig


def main() -> None:
    first = ChaosMockProvider("mock-first")
    first.down = True
    second = ChaosMockProvider("mock-second")
    providers = [first, second]
    quotas = {
        provider.name: ProviderQuotaConfig(rpm_limit=20, tpm_limit=12_000)
        for provider in providers
    }
    gateway = Gateway(providers, quotas)
    prompts = [
        "Explain an LRU cache briefly.",
        "What does a sliding window track?",
        "Describe a priority queue.",
        "How does provider ranking work?",
        "What is a cache hit?",
        "Explain an LRU cache briefly.",
    ]

    for prompt in prompts:
        response = gateway.complete(LLMRequest(prompt))
        print(f"{prompt} -> served by {response.provider}; cached={response.cached}")
        print(f"stats={gateway.stats()}")


if __name__ == "__main__":
    main()
