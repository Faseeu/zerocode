"""Application composition without importing the UI framework."""

from .agent.workspace import Workspace
from .gateway.gateway import Gateway
from .gateway.quota_tracker import ProviderQuotaConfig
from .model_config import available_models
from .agent.agent import create_agent
from .adapters.agno_provider import AgnoProvider


def build_gateway(workspace: Workspace):
    """Build a gateway and the agents needed for approvals and paused runs."""
    agents = {}
    providers = []
    quotas = {}
    for option in available_models():
        agent = create_agent(option.key, workspace)
        agents[option.key] = agent
        providers.append(AgnoProvider(option.key, agent))
        quotas[option.key] = ProviderQuotaConfig(
            rpm_limit=option.rpm_limit,
            tpm_limit=option.tpm_limit,
        )
    return Gateway(providers, quotas), agents
