"""Application composition without importing either UI framework."""

from .adapters.agno_provider import AgnoProvider
from .agent.agent import create_agent
from .agent.workspace import Workspace
from .gateway.gateway import Gateway
from .gateway.quota_tracker import ProviderQuotaConfig
from .model_config import available_models


def build_gateway(workspace: Workspace) -> Gateway:
    """Build the gateway and give its agents the shared workspace."""
    providers = []
    quotas = {}
    skipped_models: list[tuple[str, str]] = []
    for option in available_models():
        try:
            agent = create_agent(option.key, workspace)
        except (ImportError, ValueError) as exc:
            skipped_models.append((option.label, str(exc)))
            continue
        providers.append(AgnoProvider(option.key, agent))
        quotas[option.key] = ProviderQuotaConfig(
            rpm_limit=option.rpm_limit,
            tpm_limit=option.tpm_limit,
        )
    gateway = Gateway(providers, quotas)
    gateway.skipped_models = skipped_models
    return gateway
