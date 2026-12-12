import os

from .adapters.groq_provider import GroqProvider
from .gateway.gateway import Gateway
from .gateway.quota_tracker import ProviderQuotaConfig


def build_gateway() -> Gateway:
    key = os.environ.get("GROQ_API_KEY")
    if not key:
        raise SystemExit("Set GROQ_API_KEY first.")
    # placeholder limits: set them from your Groq dashboard
    return Gateway([GroqProvider(key)], {"groq": ProviderQuotaConfig(20, 12000)})

    