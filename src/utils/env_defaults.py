import os
from typing import Optional

from . import config


def default_provider() -> str:
    if os.getenv("OPENROUTER_MODEL", "").strip():
        return "openrouter"
    default_llm = os.getenv("DEFAULT_LLM", "").strip()
    return default_llm or "openrouter"


def default_model(provider: Optional[str] = None) -> str:
    provider = provider or default_provider()
    provider_env_key = f"{provider.upper()}_MODEL"
    model = os.getenv(provider_env_key, "").strip()
    if model:
        return model

    env_key = "DEFAULT_LLM_MODEL"
    model = os.getenv(env_key, "").strip()
    if model:
        return model
    # fallback to first configured model for provider
    try:
        models = config.model_names.get(provider, [])
        if models:
            return models[0]
    except Exception:
        pass
    return ""


def api_key_for(provider: str) -> str:
    env_key = f"{provider.upper()}_API_KEY"
    key = os.getenv(env_key, "")
    if key:
        return key

    # OpenRouter is often configured through OpenAI-compatible env keys.
    if provider == "openrouter":
        openai_endpoint = os.getenv("OPENAI_ENDPOINT", "")
        if "openrouter.ai" in openai_endpoint:
            return os.getenv("OPENAI_API_KEY", "")

    return ""


def endpoint_for(provider: str) -> str:
    env_key = f"{provider.upper()}_ENDPOINT"
    endpoint = os.getenv(env_key, "")
    if endpoint:
        return endpoint

    # OpenRouter is often configured through OpenAI-compatible env keys.
    if provider == "openrouter":
        openai_endpoint = os.getenv("OPENAI_ENDPOINT", "")
        if "openrouter.ai" in openai_endpoint:
            return openai_endpoint

    return ""
