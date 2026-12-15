"""Direct-provider chat model catalog.

OpenRouter is intentionally not included. Entries use provider API keys and
listed model IDs. Trial-credit entries are explicitly marked; they are not
permanent free tiers. Quotas and account grants can vary by provider/account.
"""

from dataclasses import dataclass
import importlib
import inspect
import os


@dataclass(frozen=True)
class ModelOption:
    key: str
    label: str
    module: str
    class_name: str
    model_id: str
    api_key_env: str
    base_url: str | None = None
    extra_env: tuple[str, ...] = ()
    rpm_limit: int = 20
    tpm_limit: int = 12_000
    # Provider-published daily/monthly limits are descriptive only. The gateway
    # currently enforces only the RPM/TPM sliding-window limits above.
    rpd_limit: int | None = None
    tpd_limit: int | None = None
    monthly_limit: int | None = None
    quota_note: str = "Check the provider console for account-specific limits."
    free_models_note: str = ""
    paid_opt_in: bool = False


# Catalog is for chat models that can serve as ZeroCode agents, not embeddings,
# image/audio generation, moderation-only, or reranking models.
MODEL_OPTIONS = (
    # Groq free Developer plan; models/rates are per provider's free-tier docs.
    ModelOption("groq-gpt-oss-120b", "Groq · GPT-OSS 120B · free", "agno.models.groq", "Groq",
                "openai/gpt-oss-120b", "GROQ_API_KEY", rpm_limit=30, tpm_limit=8_000,
                rpd_limit=1_000, tpd_limit=200_000,
                quota_note="Free plan: 30 RPM, 1,000 RPD, 8K TPM, 200K TPD (organization-level).",
                free_models_note="openai/gpt-oss-120b, openai/gpt-oss-20b, qwen/qwen3.8-27b"),
    ModelOption("groq-gpt-oss-20b", "Groq · GPT-OSS 20B · free", "agno.models.groq", "Groq",
                "openai/gpt-oss-20b", "GROQ_API_KEY", rpm_limit=30, tpm_limit=8_000,
                rpd_limit=1_000, tpd_limit=200_000,
                quota_note="Free plan: 30 RPM, 1,000 RPD, 8K TPM, 200K TPD (organization-level).",
                free_models_note="openai/gpt-oss-120b, openai/gpt-oss-20b, qwen/qwen3.8-27b"),
    ModelOption("groq-qwen", "Groq · Qwen 3.8 27B · free", "agno.models.groq", "Groq",
                "qwen/qwen3.8-27b", "GROQ_API_KEY", rpm_limit=30, tpm_limit=8_000,
                rpd_limit=1_000, tpd_limit=200_000,
                quota_note="Free plan: 30 RPM, 1,000 RPD, 8K TPM, 200K TPD (organization-level).",
                free_models_note="openai/gpt-oss-120b, openai/gpt-oss-20b, qwen/qwen3.8-27b"),

    # Google AI Studio free tier using Agno's native Gemini adapter.
    ModelOption("gemini-4-hydrogen", "Google AI Studio · Gemini 4 Hydrogen · free", "agno.models.google", "Gemini",
                "gemini-4-hydrogen", "GEMINI_API_KEY",
                quota_note="Google AI Studio free tier; per-project limits shown in AI Studio. Free-tier data may be used to improve Google products.",
                free_models_note="gemini-4-hydrogen is free on the Standard free tier; check project-specific limits in AI Studio."),
    ModelOption("gemini-3.8-flash", "Google AI Studio · Gemini 3.8 Flash · free", "agno.models.google", "Gemini",
                "gemini-3.8-flash", "GEMINI_API_KEY",
                quota_note="Google AI Studio free tier; per-project limits shown in AI Studio. Free-tier data may be used to improve Google products.",
                free_models_note="gemini-3.8-flash is free on the Standard free tier; check project-specific limits in AI Studio."),
    ModelOption("gemini-3.6-flash", "Google AI Studio · Gemini 3.6 Flash · free", "agno.models.google", "Gemini",
                "gemini-3.6-flash", "GEMINI_API_KEY",
                quota_note="Google AI Studio free tier; per-project limits shown in AI Studio. Free-tier data may be used to improve Google products.",
                free_models_note="gemini-3.6-flash is free on the Standard free tier; check project-specific limits in AI Studio."),
    ModelOption("gemini-3.5-flash-lite", "Google AI Studio · Gemini 3.5 Flash-Lite · free", "agno.models.google", "Gemini",
                "gemini-3.5-flash-lite", "GEMINI_API_KEY",
                quota_note="Google AI Studio free tier; per-project limits shown in AI Studio. Free-tier data may be used to improve Google products.",
                free_models_note="gemini-3.5-flash-lite is free on the Standard free tier; check project-specific limits in AI Studio."),
    ModelOption("gemini-3.1-flash-lite", "Google AI Studio · Gemini 3.1 Flash-Lite · free", "agno.models.google", "Gemini",
                "gemini-3.1-flash-lite", "GEMINI_API_KEY",
                quota_note="Google AI Studio free tier; per-project limits shown in AI Studio. Free-tier data may be used to improve Google products.",
                free_models_note="gemini-3.1-flash-lite is free on the Standard free tier; check project-specific limits in AI Studio."),

    # Z.ai lists these Flash API models at $0. No native Z.ai model adapter is
    # provided by Agno, so these use its OpenAI-compatible chat adapter.
    ModelOption("zai-glm-4.7-flash", "Z.ai · GLM-4.7-Flash · free", "agno.models.openai", "OpenAIChat",
                "glm-4.7-flash", "ZAI_API_KEY", "https://api.z.ai/api/paas/v4",
                quota_note="No numeric free-tier request/token cap is published; check Z.ai console.",
                free_models_note="glm-4.7-flash, glm-4.5-flash, glm-4.6v-flash"),
    ModelOption("zai-glm-4.5-flash", "Z.ai · GLM-4.5-Flash · free", "agno.models.openai", "OpenAIChat",
                "glm-4.5-flash", "ZAI_API_KEY", "https://api.z.ai/api/paas/v4",
                quota_note="No numeric free-tier request/token cap is published; check Z.ai console.",
                free_models_note="glm-4.7-flash, glm-4.5-flash, glm-4.6v-flash"),
    ModelOption("zai-glm-4.6v-flash", "Z.ai · GLM-4.6V-Flash · free", "agno.models.openai", "OpenAIChat",
                "glm-4.6v-flash", "ZAI_API_KEY", "https://api.z.ai/api/paas/v4",
                quota_note="No numeric free-tier request/token cap is published; check Z.ai console.",
                free_models_note="glm-4.7-flash, glm-4.5-flash, glm-4.6v-flash"),

    # NVIDIA Build API free endpoint/trial. NVIDIA does not publish fixed caps.
    ModelOption("nvidia-glm-5-3-flash", "NVIDIA NIM · GLM-5.3-Flash · free endpoint", "agno.models.openai", "OpenAIChat",
                "z-ai/glm-5-3-flash", "NVIDIA_API_KEY", "https://integrate.api.nvidia.com/v1",
                quota_note="Free endpoint / developer trial; fixed rate limits are not published and may vary.",
                free_models_note="Free endpoints change; catalog includes Z.ai GLM-5.3-Flash, NVIDIA Nemotron 3.5 Super, and Nemotron 3.5 Bolt E4B among other modalities."),
    ModelOption("nvidia-nemotron-3-5-super", "NVIDIA NIM · Nemotron 3.5 Super · free endpoint", "agno.models.openai", "OpenAIChat",
                "nvidia/nemotron-3.5-super-vl-120b-a12b", "NVIDIA_API_KEY", "https://integrate.api.nvidia.com/v1",
                quota_note="Free endpoint / developer trial; fixed rate limits are not published and may vary.",
                free_models_note="Free endpoints change; catalog includes Z.ai GLM-5.3-Flash, NVIDIA Nemotron 3.5 Super, and Nemotron 3.5 Bolt E4B among other modalities."),
    ModelOption("nvidia-nemotron-3-5-bolt", "NVIDIA NIM · Nemotron 3.5 Bolt E4B · free endpoint", "agno.models.openai", "OpenAIChat",
                "nvidia/nemotron-3.5-bolt-e4b", "NVIDIA_API_KEY", "https://integrate.api.nvidia.com/v1",
                quota_note="Free endpoint / developer trial; fixed rate limits are not published and may vary.",
                free_models_note="Current chat/agent Free Endpoints include GLM-5.3-Flash, Nemotron 3.5 Super VL, Nemotron 3.5 Bolt E4B, Nemotron 3.5 Lightning, Nemotron 3 Ultra, MiniMax M3.1 Flash, Step 5 Preview, and Inkling 2 Small."),
    ModelOption("nvidia-minimax-m3-1-flash", "NVIDIA NIM · MiniMax M3.1 Flash · free endpoint", "agno.models.openai", "OpenAIChat",
                "minimaxai/minimax-m3.1-flash", "NVIDIA_API_KEY", "https://integrate.api.nvidia.com/v1",
                quota_note="Free endpoint / developer trial; fixed rate limits are not published and may vary.",
                free_models_note="Current chat/agent Free Endpoints include GLM-5.3-Flash, Nemotron 3.5 Super VL, Nemotron 3.5 Bolt E4B, Nemotron 3.5 Lightning, Nemotron 3 Ultra, MiniMax M3.1 Flash, Step 5 Preview, and Inkling 2 Small."),
    ModelOption("nvidia-step-5-preview", "NVIDIA NIM · Step 5 Preview · free endpoint", "agno.models.openai", "OpenAIChat",
                "stepfun-ai/step-5-preview", "NVIDIA_API_KEY", "https://integrate.api.nvidia.com/v1",
                quota_note="Free endpoint / developer trial; fixed rate limits are not published and may vary.",
                free_models_note="Current chat/agent Free Endpoints include GLM-5.3-Flash, Nemotron 3.5 Super VL, Nemotron 3.5 Bolt E4B, Nemotron 3.5 Lightning, Nemotron 3 Ultra, MiniMax M3.1 Flash, Step 5 Preview, and Inkling 2 Small."),
    ModelOption("nvidia-inkling-2-small", "NVIDIA NIM · Inkling 2 Small · free endpoint", "agno.models.openai", "OpenAIChat",
                "thinkingmachines/inkling-2-small", "NVIDIA_API_KEY", "https://integrate.api.nvidia.com/v1",
                quota_note="Free endpoint / developer trial; fixed rate limits are not published and may vary.",
                free_models_note="Current chat/agent Free Endpoints include GLM-5.3-Flash, Nemotron 3.5 Super VL, Nemotron 3.5 Bolt E4B, Nemotron 3.5 Lightning, Nemotron 3 Ultra, MiniMax M3.1 Flash, Step 5 Preview, and Inkling 2 Small."),
    ModelOption("nvidia-nemotron-3-5-lightning", "NVIDIA NIM · Nemotron 3.5 Lightning · free endpoint", "agno.models.openai", "OpenAIChat",
                "nvidia/nemotron-3.5-lightning-30b-a3b", "NVIDIA_API_KEY", "https://integrate.api.nvidia.com/v1",
                quota_note="Free endpoint / developer trial; fixed rate limits are not published and may vary.",
                free_models_note="Current chat/agent Free Endpoints include GLM-5.3-Flash, Nemotron 3.5 Super VL, Nemotron 3.5 Bolt E4B, Nemotron 3.5 Lightning, Nemotron 3 Ultra, MiniMax M3.1 Flash, Step 5 Preview, and Inkling 2 Small."),
    ModelOption("nvidia-nemotron-3-ultra", "NVIDIA NIM · Nemotron 3 Ultra · free endpoint", "agno.models.openai", "OpenAIChat",
                "nvidia/nemotron-3-ultra-550b-a55b", "NVIDIA_API_KEY", "https://integrate.api.nvidia.com/v1",
                quota_note="Free endpoint / developer trial; fixed rate limits are not published and may vary.",
                free_models_note="Current chat/agent Free Endpoints include GLM-5.3-Flash, Nemotron 3.5 Super VL, Nemotron 3.5 Bolt E4B, Nemotron 3.5 Lightning, Nemotron 3 Ultra, MiniMax M3.1 Flash, Step 5 Preview, and Inkling 2 Small."),
    ModelOption("nvidia-inkling-2-mini", "NVIDIA NIM · Inkling 2 Mini · free endpoint", "agno.models.openai", "OpenAIChat",
                "thinkingmachines/inkling-2-mini", "NVIDIA_API_KEY", "https://integrate.api.nvidia.com/v1",
                quota_note="Free endpoint / developer trial; fixed rate limits are not published and may vary.",
                free_models_note="Current chat/agent Free Endpoints include GLM-5.3-Flash, Nemotron 3.5 Super VL, Nemotron 3.5 Bolt E4B, Nemotron 3.5 Lightning, Nemotron 3 Ultra, MiniMax M3.1 Flash, Step 5 Preview, and Inkling 2 Small."),

    # Cohere trial keys are $0 and no-card; 1,000 monthly calls, 20 chat RPM.
    ModelOption("cohere-north-mini-code", "Cohere · North Mini Code · free trial", "agno.models.openai", "OpenAIChat",
                "north-mini-code-1.0", "COHERE_TRIAL_API_KEY", "https://api.cohere.ai/compatibility/v1",
                rpm_limit=20, monthly_limit=1_000,
                quota_note="Trial key: 20 chat RPM and 1,000 API calls/month total. Evaluation only; not for commercial use.",
                free_models_note="Trial-key chat models: North Mini Code, Command A+, Command A Reasoning, Command A Translate, Command A Vision, Command A, Command R+, Command R, Command R7B."),
    ModelOption("cohere-command-a-plus", "Cohere · Command A+ · free trial", "agno.models.openai", "OpenAIChat",
                "command-a-plus-05-2026", "COHERE_TRIAL_API_KEY", "https://api.cohere.ai/compatibility/v1",
                rpm_limit=20, monthly_limit=1_000,
                quota_note="Trial key: 20 chat RPM and 1,000 API calls/month total. Evaluation only; not for commercial use.",
                free_models_note="Trial-key chat models: North Mini Code, Command A+, Command A Reasoning, Command A Translate, Command A Vision, Command A, Command R+, Command R, Command R7B."),
    ModelOption("cohere-command-a", "Cohere · Command A · free trial", "agno.models.openai", "OpenAIChat",
                "command-a-03-2025", "COHERE_TRIAL_API_KEY", "https://api.cohere.ai/compatibility/v1",
                rpm_limit=20, monthly_limit=1_000,
                quota_note="Trial key: 20 chat RPM and 1,000 API calls/month total. Evaluation only; not for commercial use.",
                free_models_note="Trial-key chat models: North Mini Code, Command A+, Command A Reasoning, Command A Translate, Command A Vision, Command A, Command R+, Command R, Command R7B."),
    ModelOption("cohere-command-r-plus", "Cohere · Command R+ · free trial", "agno.models.openai", "OpenAIChat",
                "command-r-plus-08-2024", "COHERE_TRIAL_API_KEY", "https://api.cohere.ai/compatibility/v1",
                rpm_limit=20, monthly_limit=1_000,
                quota_note="Trial key: 20 chat RPM and 1,000 API calls/month total. Evaluation only; not for commercial use.",
                free_models_note="Trial-key chat models: North Mini Code, Command A+, Command A Reasoning, Command A Translate, Command A Vision, Command A, Command R+, Command R, Command R7B."),
    ModelOption("cohere-command-r", "Cohere · Command R · free trial", "agno.models.openai", "OpenAIChat",
                "command-r-08-2024", "COHERE_TRIAL_API_KEY", "https://api.cohere.ai/compatibility/v1",
                rpm_limit=20, monthly_limit=1_000,
                quota_note="Trial key: 20 chat RPM and 1,000 API calls/month total. Evaluation only; not for commercial use.",
                free_models_note="Trial-key chat models: North Mini Code, Command A+, Command A Reasoning, Command A Translate, Command A Vision, Command A, Command R+, Command R, Command R7B."),
    ModelOption("cohere-command-r7b", "Cohere · Command R7B · free trial", "agno.models.openai", "OpenAIChat",
                "command-r7b-12-2024", "COHERE_TRIAL_API_KEY", "https://api.cohere.ai/compatibility/v1",
                rpm_limit=20, monthly_limit=1_000,
                quota_note="Trial key: 20 chat RPM and 1,000 API calls/month total. Evaluation only; not for commercial use.",
                free_models_note="Trial-key chat models: North Mini Code, Command A+, Command A Reasoning, Command A Translate, Command A Vision, Command A, Command R+, Command R, Command R7B."),
    ModelOption("cohere-command-a-reasoning", "Cohere · Command A Reasoning · free trial", "agno.models.openai", "OpenAIChat",
                "command-a-reasoning-08-2025", "COHERE_TRIAL_API_KEY", "https://api.cohere.ai/compatibility/v1",
                rpm_limit=20, monthly_limit=1_000,
                quota_note="Trial key: 20 chat RPM and 1,000 API calls/month total. Evaluation only; not for commercial use.",
                free_models_note="Trial-key chat models: North Mini Code, Command A+, Command A Reasoning, Command A Translate, Command A Vision, Command A, Command R+, Command R, Command R7B."),
    ModelOption("cohere-command-a-translate", "Cohere · Command A Translate · free trial", "agno.models.openai", "OpenAIChat",
                "command-a-translate-08-2025", "COHERE_TRIAL_API_KEY", "https://api.cohere.ai/compatibility/v1",
                rpm_limit=20, monthly_limit=1_000,
                quota_note="Trial key: 20 chat RPM and 1,000 API calls/month total. Evaluation only; not for commercial use.",
                free_models_note="Trial-key chat models: North Mini Code, Command A+, Command A Reasoning, Command A Translate, Command A Vision, Command A, Command R+, Command R, Command R7B."),
    ModelOption("cohere-command-a-vision", "Cohere · Command A Vision · free trial", "agno.models.openai", "OpenAIChat",
                "command-a-vision-07-2025", "COHERE_TRIAL_API_KEY", "https://api.cohere.ai/compatibility/v1",
                rpm_limit=20, monthly_limit=1_000,
                quota_note="Trial key: 20 chat RPM and 1,000 API calls/month total. Evaluation only; not for commercial use.",
                free_models_note="Trial-key chat models: North Mini Code, Command A+, Command A Reasoning, Command A Translate, Command A Vision, Command A, Command R+, Command R, Command R7B."),

    # DeepSeek native Agno adapter. Signup grants are promotional and not
    # guaranteed; API calls are paid when no grant is available/after it runs out.
    ModelOption("deepseek-flash", "DeepSeek · V4.1 Flash · signup credit if granted", "agno.models.deepseek", "DeepSeek",
                "deepseek-flash", "DEEPSEEK_API_KEY",
                quota_note="PAID unless a promotional grant is visible in your account. DeepSeek is prepaid/pay-per-token; grants are not guaranteed. Explicitly opt in with ZEROCODE_ALLOW_PAID_MODELS=1 only after checking balance and disabling auto top-up.",
                free_models_note="deepseek-flash is not a permanent free tier. Signup credits are account-specific and not guaranteed.",
                paid_opt_in=True),

    # FreeInference (Harvard SEAS / MadSys Lab): no payment or card; quota
    # renews daily and is adjusted dynamically. Intended for research/education.
    ModelOption("freeinference-glm-5-3-flash", "FreeInference · GLM-5.3-Flash · free", "agno.models.openai", "OpenAIChat",
                "glm-5.3-flash", "FREEINFERENCE_API_KEY", "https://freeinference.org/v1",
                quota_note="Requires provider account/key approval; approval is not immediate/guaranteed. Free for research/education; no card or credit purchase. Account quota is dynamic, resets daily at 00:00 UTC; HTTP 429 when exhausted.",
                free_models_note="Free: glm-5.3-flash, deepseek-v4-flash, qwen3.6-35b; confirm availability for your key via GET /v1/models."),
    ModelOption("freeinference-deepseek-v4-flash", "FreeInference · DeepSeek V4 Flash · free", "agno.models.openai", "OpenAIChat",
                "deepseek-v4-flash", "FREEINFERENCE_API_KEY", "https://freeinference.org/v1",
                quota_note="Requires provider account/key approval; approval is not immediate/guaranteed. Free for research/education; no card or credit purchase. Account quota is dynamic, resets daily at 00:00 UTC; HTTP 429 when exhausted.",
                free_models_note="Free: glm-5.3-flash, deepseek-v4-flash, qwen3.6-35b; confirm availability for your key via GET /v1/models."),


    ModelOption("openai-mini", "OpenAI · GPT-4.1 mini (paid)", "agno.models.openai", "OpenAIChat",
                "gpt-4.1-mini", "OPENAI_API_KEY", paid_opt_in=True),
)


def _configured(option: ModelOption) -> bool:
    if option.paid_opt_in and os.environ.get("ZEROCODE_ALLOW_PAID_MODELS") != "1":
        return False
    return bool(os.environ.get(option.api_key_env)) and all(
        os.environ.get(name) for name in option.extra_env
    )


def available_models() -> tuple[ModelOption, ...]:
    """Only offer models whose provider credentials are configured."""
    return tuple(option for option in MODEL_OPTIONS if _configured(option))


def provider_setup_message() -> str:
    """Explain the configured credential choices and the paid-model opt-in."""
    key_names = sorted({option.api_key_env for option in MODEL_OPTIONS})
    message = "Set at least one provider API key: " + ", ".join(key_names) + "."
    if any(option.paid_opt_in for option in MODEL_OPTIONS):
        message += " Paid models additionally require ZEROCODE_ALLOW_PAID_MODELS=1."
    return message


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
    if not _configured(option):
        required = ", ".join((option.api_key_env, *option.extra_env))
        raise ValueError(f"Set {required} to use {option.label}.")
    model_class = getattr(importlib.import_module(option.module), option.class_name)
    parameters = {
        "id": option.model_id,
        "api_key": os.environ[option.api_key_env],
        "max_retries": 0,
        "retry_with_guidance": False,
        "retries": 0,
    }
    if option.base_url:
        parameters["base_url"] = option.base_url
    # Native provider adapters expose different constructor options. Pass only
    # the parameters supported by the selected Agno model class.
    signature = inspect.signature(model_class)
    if not any(parameter.kind is inspect.Parameter.VAR_KEYWORD for parameter in signature.parameters.values()):
        parameters = {key: value for key, value in parameters.items() if key in signature.parameters}
    return model_class(**parameters)
