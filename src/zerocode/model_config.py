"""Small model catalog used by the Streamlit picker and Agno agent.

Add a model by adding one ModelOption. New provider SDKs can be declared as
optional dependencies alongside the provider's model class in Agno.
"""

from dataclasses import dataclass
import importlib
import os


@dataclass(frozen=True)
class ModelOption:
    key: str
    label: str
    module: str
    class_name: str
    model_id: str
    api_key_env: str


MODEL_OPTIONS = (
    ModelOption(
        "groq-qwen", "Groq · Qwen 3.8 27B", "agno.models.groq", "Groq",
        "qwen/qwen3.8-27b", "GROQ_API_KEY",
    ),
    ModelOption(
        "groq-gpt-oss", "Groq · GPT-OSS 20B", "agno.models.groq", "Groq",
        "openai/gpt-oss-20b", "GROQ_API_KEY",
    ),
    ModelOption(
        "openai-mini", "OpenAI · GPT-4.1 mini", "agno.models.openai", "OpenAIChat",
        "gpt-4.1-mini", "OPENAI_API_KEY",
    ),
)


def available_models() -> tuple[ModelOption, ...]:
    """Only offer models whose provider credentials are configured."""
    return tuple(option for option in MODEL_OPTIONS if os.environ.get(option.api_key_env))


@dataclass(frozen=True)
class GatewayModels:
    groq_primary: str
    groq_fallback: str


def load_model_config() -> GatewayModels:
    """Legacy gateway model IDs, sourced from this same central catalog."""
    return GatewayModels(
        os.environ.get("ZEROCODE_GROQ_MODEL", MODEL_OPTIONS[0].model_id),
        os.environ.get("ZEROCODE_GROQ_FALLBACK_MODEL", MODEL_OPTIONS[1].model_id),
    )


def default_model_key(options: tuple[ModelOption, ...] | None = None) -> str:
    choices = options if options is not None else available_models()
    requested = os.environ.get("ZEROCODE_MODEL")
    if requested and any(option.key == requested for option in choices):
        return requested
    return choices[0].key if choices else ""


def create_model(model_key: str):
    option = next((item for item in MODEL_OPTIONS if item.key == model_key), None)
    if option is None:
        raise ValueError(f"Unknown model selection: {model_key}")
    if not os.environ.get(option.api_key_env):
        raise ValueError(f"Set {option.api_key_env} to use {option.label}.")
    model_class = getattr(importlib.import_module(option.module), option.class_name)
    model = model_class(
        id=option.model_id,
        api_key=os.environ[option.api_key_env],
        max_retries=0,
        retry_with_guidance=False,
        retries=0,
    )
    return model
