"""Central model configuration for provider adapters.

Set ZEROCODE_GROQ_MODEL and ZEROCODE_GROQ_FALLBACK_MODEL to override the
Groq defaults without editing adapter or bootstrap code.
"""

from dataclasses import dataclass
import os


@dataclass(frozen=True)
class ModelConfig:
    groq_primary: str
    groq_fallback: str


def load_model_config() -> ModelConfig:
    """Load model IDs at provider construction time so environment overrides apply."""
    return ModelConfig(
        groq_primary=os.environ.get("ZEROCODE_GROQ_MODEL", "qwen/qwen3.8-27b"),
        groq_fallback=os.environ.get(
            "ZEROCODE_GROQ_FALLBACK_MODEL", "openai/gpt-oss-20b"
        ),
    )
