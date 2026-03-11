import json
import os

import gradio as gr
from gradio.components import Component
from typing import Any, Dict, Optional
from src.webui.webui_manager import WebuiManager
from src.utils import config
import logging
from functools import partial
from src.utils import openrouter_client, env_defaults

logger = logging.getLogger(__name__)


def _env_int(name: str, default: int) -> int:
    raw = os.getenv(name, "")
    try:
        return int(raw) if raw else default
    except (TypeError, ValueError):
        return default


def _select_model_value(provider: str, models: list[str], current_model: str = "") -> str:
    default_model = env_defaults.default_model(provider)
    if current_model:
        if not models or current_model in models:
            return current_model
        # Keep custom model if user typed one and allow_custom_value is enabled.
        return current_model
    if default_model:
        return default_model
    return models[0] if models else ""


def update_model_dropdown(llm_provider, current_model: str = "", base_url: str = "", api_key: str = "", force_refresh: bool = False):
    """
    Update the model name dropdown with available models for the selected provider.
    """
    provider = llm_provider or ""
    try:
        if provider == "openrouter":
            resolved_base_url = base_url or env_defaults.endpoint_for(provider) or None
            resolved_api_key = api_key or env_defaults.api_key_for(provider) or None
            models = openrouter_client.get_models(
                base_url=resolved_base_url,
                api_key=resolved_api_key,
                force_refresh=force_refresh,
            )
            if models:
                return gr.Dropdown(
                    choices=models,
                    value=_select_model_value(provider, models, current_model),
                    interactive=True,
                    allow_custom_value=True,
                )
            # fall through to static list if no dynamic models
        if provider in config.model_names:
            models = config.model_names[provider]
            if models:
                return gr.Dropdown(
                    choices=models,
                    value=_select_model_value(provider, models, current_model),
                    interactive=True,
                    allow_custom_value=True,
                )
    except Exception:
        pass

    return gr.Dropdown(
        choices=[],
        value=_select_model_value(provider, [], current_model),
        interactive=True,
        allow_custom_value=True,
    )


def update_provider_defaults(provider: str):
    provider = provider or ""
    return (
        gr.update(value=env_defaults.endpoint_for(provider)),
        gr.update(value=env_defaults.api_key_for(provider)),
    )


async def update_mcp_server(mcp_file: str, webui_manager: WebuiManager):
    """
    Update the MCP server.
    """
    if hasattr(webui_manager, "bu_controller") and webui_manager.bu_controller:
        logger.warning("⚠️ Close controller because mcp file has changed!")
        await webui_manager.bu_controller.close_mcp_client()
        webui_manager.bu_controller = None

    if not mcp_file or not os.path.exists(mcp_file) or not mcp_file.endswith('.json'):
        logger.warning(f"{mcp_file} is not a valid MCP file.")
        return None, gr.update(visible=False)

    with open(mcp_file, 'r') as f:
        mcp_server = json.load(f)

    return json.dumps(mcp_server, indent=2), gr.update(visible=True)


def create_agent_settings_tab(webui_manager: WebuiManager):
    """
    Creates an agent settings tab.
    """
    input_components = set(webui_manager.get_components())
    tab_components = {}

    with gr.Group():
        with gr.Column():
            override_system_prompt = gr.Textbox(label="Override system prompt", lines=4, interactive=True)
            extend_system_prompt = gr.Textbox(label="Extend system prompt", lines=4, interactive=True)

    with gr.Group():
        mcp_json_file = gr.File(label="MCP server json", interactive=True, file_types=[".json"])
        mcp_server_config = gr.Textbox(label="MCP server", lines=6, interactive=True, visible=False)

    with gr.Group():
        with gr.Row():
            default_provider = env_defaults.default_provider()
            llm_provider = gr.Dropdown(
                choices=[provider for provider, model in config.model_names.items()],
                label="LLM Provider",
                value=default_provider,
                info="Select LLM provider for LLM",
                interactive=True
            )
            # Determine initial model choices using provider defaults and dynamic OpenRouter discovery.
            default_base_url = env_defaults.endpoint_for(default_provider)
            default_api_key = env_defaults.api_key_for(default_provider)
            if default_provider == "openrouter":
                models = openrouter_client.get_models(base_url=default_base_url or None, api_key=default_api_key or None)
                initial_choices = models or config.model_names.get("openrouter", [])
            else:
                initial_choices = config.model_names.get(default_provider, [])
            initial_value = _select_model_value(default_provider, initial_choices)

            llm_model_name = gr.Dropdown(
                label="LLM Model Name",
                choices=initial_choices,
                value=initial_value,
                interactive=True,
                allow_custom_value=True,
                info="Select a model in the dropdown options or directly type a custom model name"
            )
            refresh_models_btn = gr.Button(value="Refresh Models", variant="secondary")
        with gr.Row():
            llm_temperature = gr.Slider(
                minimum=0.0,
                maximum=2.0,
                value=0.6,
                step=0.1,
                label="LLM Temperature",
                info="Controls randomness in model outputs",
                interactive=True
            )

            use_vision = gr.Checkbox(
                label="Use Vision",
                value=True,
                info="Enable Vision(Input highlighted screenshot into LLM)",
                interactive=True
            )

            ollama_num_ctx = gr.Slider(
                minimum=2 ** 8,
                maximum=2 ** 16,
                value=16000,
                step=1,
                label="Ollama Context Length",
                info="Controls max context length model needs to handle (less = faster)",
                visible=False,
                interactive=True
            )

        with gr.Row():
            llm_base_url = gr.Textbox(
                label="Base URL",
                value=default_base_url,
                info="API endpoint URL (if required)"
            )
            llm_api_key = gr.Textbox(
                label="API Key",
                type="password",
                value=default_api_key,
                info="Your API key (leave blank to use .env)"
            )

    with gr.Group():
        with gr.Row():
            planner_llm_provider = gr.Dropdown(
                choices=[provider for provider, model in config.model_names.items()],
                label="Planner LLM Provider",
                info="Select LLM provider for LLM",
                value=None,
                interactive=True
            )
            planner_llm_model_name = gr.Dropdown(
                label="Planner LLM Model Name",
                interactive=True,
                allow_custom_value=True,
                info="Select a model in the dropdown options or directly type a custom model name"
            )
        with gr.Row():
            planner_llm_temperature = gr.Slider(
                minimum=0.0,
                maximum=2.0,
                value=0.6,
                step=0.1,
                label="Planner LLM Temperature",
                info="Controls randomness in model outputs",
                interactive=True
            )

            planner_use_vision = gr.Checkbox(
                label="Use Vision(Planner LLM)",
                value=False,
                info="Enable Vision(Input highlighted screenshot into LLM)",
                interactive=True
            )

            planner_ollama_num_ctx = gr.Slider(
                minimum=2 ** 8,
                maximum=2 ** 16,
                value=16000,
                step=1,
                label="Ollama Context Length",
                info="Controls max context length model needs to handle (less = faster)",
                visible=False,
                interactive=True
            )

        with gr.Row():
            planner_llm_base_url = gr.Textbox(
                label="Base URL",
                value="",
                info="API endpoint URL (if required)"
            )
            planner_llm_api_key = gr.Textbox(
                label="API Key",
                type="password",
                value="",
                info="Your API key (leave blank to use .env)"
            )

    with gr.Row():
        max_steps = gr.Slider(
            minimum=1,
            maximum=1000,
            value=100,
            step=1,
            label="Max Run Steps",
            info="Maximum number of steps the agent will take",
            interactive=True
        )
        max_actions = gr.Slider(
            minimum=1,
            maximum=100,
            value=10,
            step=1,
            label="Max Number of Actions",
            info="Maximum number of actions the agent will take per step",
            interactive=True
        )

    with gr.Row():
        max_input_tokens = gr.Number(
            label="Max Input Tokens",
            value=_env_int(
                "MAX_INPUT_TOKENS",
                _env_int("MAX_TOKENS", _env_int("BROWSER_USE_MAX_INPUT_TOKENS", 128000)),
            ),
            precision=0,
            interactive=True
        )
        tool_calling_method = gr.Dropdown(
            label="Tool Calling Method",
            value="auto",
            interactive=True,
            allow_custom_value=True,
            choices=['function_calling', 'json_mode', 'raw', 'auto', 'tools', "None"],
            visible=True
        )
    tab_components.update(dict(
        override_system_prompt=override_system_prompt,
        extend_system_prompt=extend_system_prompt,
        llm_provider=llm_provider,
        llm_model_name=llm_model_name,
        llm_temperature=llm_temperature,
        use_vision=use_vision,
        ollama_num_ctx=ollama_num_ctx,
        llm_base_url=llm_base_url,
        llm_api_key=llm_api_key,
        planner_llm_provider=planner_llm_provider,
        planner_llm_model_name=planner_llm_model_name,
        planner_llm_temperature=planner_llm_temperature,
        planner_use_vision=planner_use_vision,
        planner_ollama_num_ctx=planner_ollama_num_ctx,
        planner_llm_base_url=planner_llm_base_url,
        planner_llm_api_key=planner_llm_api_key,
        max_steps=max_steps,
        max_actions=max_actions,
        max_input_tokens=max_input_tokens,
        tool_calling_method=tool_calling_method,
        mcp_json_file=mcp_json_file,
        mcp_server_config=mcp_server_config,
    ))
    webui_manager.add_components("agent_settings", tab_components)

    llm_provider.change(
        fn=lambda x: gr.update(visible=x == "ollama"),
        inputs=llm_provider,
        outputs=ollama_num_ctx
    )
    llm_provider.change(
        update_provider_defaults,
        inputs=[llm_provider],
        outputs=[llm_base_url, llm_api_key]
    )
    llm_provider.change(
        lambda provider, model, base_url, api_key: update_model_dropdown(
            provider,
            current_model=model,
            base_url=base_url,
            api_key=api_key,
        ),
        inputs=[llm_provider, llm_model_name, llm_base_url, llm_api_key],
        outputs=[llm_model_name]
    )
    # Refresh button to manually re-fetch models for selected provider
    refresh_models_btn.click(
        lambda provider, model, base_url, api_key: update_model_dropdown(
            provider,
            current_model=model,
            base_url=base_url,
            api_key=api_key,
            force_refresh=True,
        ),
        inputs=[llm_provider, llm_model_name, llm_base_url, llm_api_key],
        outputs=[llm_model_name]
    )
    planner_llm_provider.change(
        fn=lambda x: gr.update(visible=x == "ollama"),
        inputs=[planner_llm_provider],
        outputs=[planner_ollama_num_ctx]
    )
    planner_llm_provider.change(
        update_provider_defaults,
        inputs=[planner_llm_provider],
        outputs=[planner_llm_base_url, planner_llm_api_key]
    )
    planner_llm_provider.change(
        lambda provider, model, base_url, api_key: update_model_dropdown(
            provider,
            current_model=model,
            base_url=base_url,
            api_key=api_key,
        ),
        inputs=[planner_llm_provider, planner_llm_model_name, planner_llm_base_url, planner_llm_api_key],
        outputs=[planner_llm_model_name]
    )

    async def update_wrapper(mcp_file):
        """Wrapper for handle_pause_resume."""
        update_dict = await update_mcp_server(mcp_file, webui_manager)
        yield update_dict

    mcp_json_file.change(
        update_wrapper,
        inputs=[mcp_json_file],
        outputs=[mcp_server_config, mcp_server_config]
    )
