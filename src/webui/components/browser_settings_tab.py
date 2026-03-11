import os
from distutils.util import strtobool
import gradio as gr
import logging
from gradio.components import Component

from src.webui.webui_manager import WebuiManager
from src.utils import config

logger = logging.getLogger(__name__)


def _env_bool(name: str, default: bool) -> bool:
    raw = os.getenv(name)
    if raw is None or raw == "":
        return default
    return bool(strtobool(raw))


def _env_int(name: str, default: int) -> int:
    raw = os.getenv(name, "")
    try:
        return int(raw) if raw else default
    except (TypeError, ValueError):
        return default


async def close_browser(webui_manager: WebuiManager):
    """
    Close browser
    """
    if webui_manager.bu_current_task and not webui_manager.bu_current_task.done():
        webui_manager.bu_current_task.cancel()
        webui_manager.bu_current_task = None

    if webui_manager.bu_browser_context:
        logger.info("⚠️ Closing browser context when changing browser config.")
        await webui_manager.bu_browser_context.close()
        webui_manager.bu_browser_context = None

    if webui_manager.bu_browser:
        logger.info("⚠️ Closing browser when changing browser config.")
        await webui_manager.bu_browser.close()
        webui_manager.bu_browser = None

def create_browser_settings_tab(webui_manager: WebuiManager):
    """
    Creates a browser settings tab.
    """
    input_components = set(webui_manager.get_components())
    tab_components = {}

    with gr.Group():
        with gr.Row():
            browser_binary_path = gr.Textbox(
                label="Browser Binary Path",
                lines=1,
                interactive=True,
                value=os.getenv("BROWSER_PATH", ""),
                placeholder="e.g. '/Applications/Google\\ Chrome.app/Contents/MacOS/Google\\ Chrome'"
            )
            browser_user_data_dir = gr.Textbox(
                label="Browser User Data Dir",
                lines=1,
                interactive=True,
                value=os.getenv("BROWSER_USER_DATA", ""),
                placeholder="Leave it empty if you use your default user data",
            )
            browser_google_profile = gr.Textbox(
                label="Google Profile Directory",
                lines=1,
                interactive=True,
                value=os.getenv(
                    "BROWSER_PROFILE",
                    os.getenv(
                        "BROWSER_GOOGLE_PROFILE",
                        os.getenv("GOOGLE_PROFILE_PATH", os.getenv("PROFILE_DIRECTORY", "")),
                    ),
                ),
                placeholder="e.g. Default, Profile 1, Profile 2",
                info="Chrome profile directory name appended as --profile-directory",
            )
    with gr.Group():
        with gr.Row():
            use_own_browser = gr.Checkbox(
                label="Use Own Browser",
                value=_env_bool("USE_OWN_BROWSER", False),
                info="Use your existing browser instance",
                interactive=True
            )
            keep_browser_open = gr.Checkbox(
                label="Keep Browser Open",
                value=_env_bool("KEEP_BROWSER_OPEN", True),
                info="Keep Browser Open between Tasks",
                interactive=True
            )
            headless = gr.Checkbox(
                label="Headless Mode",
                value=_env_bool("HEADLESS", False),
                info="Run browser without GUI",
                interactive=True
            )
            disable_security = gr.Checkbox(
                label="Disable Security",
                value=_env_bool("DISABLE_SECURITY", False),
                info="Disable browser security",
                interactive=True
            )

    with gr.Group():
        with gr.Row():
            window_w = gr.Number(
                label="Window Width",
                value=_env_int("RESOLUTION_WIDTH", 1280),
                info="Browser window width",
                interactive=True
            )
            window_h = gr.Number(
                label="Window Height",
                value=_env_int("RESOLUTION_HEIGHT", 1100),
                info="Browser window height",
                interactive=True
            )
    with gr.Group():
        with gr.Row():
            chrome_debugging_port = gr.Number(
                label="Chrome Debug Port",
                value=_env_int("BROWSER_DEBUGGING_PORT", _env_int("CHROME_REMOTE_DEBUGGING_PORT", 9242)),
                precision=0,
                minimum=1,
                maximum=65535,
                info="Remote debugging port used for own-browser Chrome sessions",
                interactive=True,
            )
            cdp_url = gr.Textbox(
                label="CDP URL",
                value=os.getenv("BROWSER_CDP", ""),
                info="CDP URL for external browser remote debugging (leave empty for Use Own Browser launch)",
                interactive=True,
            )
            wss_url = gr.Textbox(
                label="WSS URL",
                value=os.getenv("BROWSER_WSS", ""),
                info="WSS URL for browser remote debugging",
                interactive=True,
            )
    with gr.Group():
        with gr.Row():
            save_recording_path = gr.Textbox(
                label="Recording Path",
                value=os.getenv("BROWSER_RECORDING_PATH", ""),
                placeholder="e.g. ./tmp/record_videos",
                info="Path to save browser recordings",
                interactive=True,
            )

            save_trace_path = gr.Textbox(
                label="Trace Path",
                value=os.getenv("BROWSER_TRACE_PATH", ""),
                placeholder="e.g. ./tmp/traces",
                info="Path to save Agent traces",
                interactive=True,
            )

        with gr.Row():
            save_agent_history_path = gr.Textbox(
                label="Agent History Save Path",
                value=os.getenv("AGENT_HISTORY_PATH", "./tmp/agent_history"),
                info="Specify the directory where agent history should be saved.",
                interactive=True,
            )
            save_download_path = gr.Textbox(
                label="Save Directory for browser downloads",
                value=os.getenv("BROWSER_DOWNLOAD_PATH", "./tmp/downloads"),
                info="Specify the directory where downloaded files should be saved.",
                interactive=True,
            )
    tab_components.update(
        dict(
            browser_binary_path=browser_binary_path,
            browser_user_data_dir=browser_user_data_dir,
            browser_google_profile=browser_google_profile,
            use_own_browser=use_own_browser,
            keep_browser_open=keep_browser_open,
            headless=headless,
            disable_security=disable_security,
            save_recording_path=save_recording_path,
            save_trace_path=save_trace_path,
            save_agent_history_path=save_agent_history_path,
            save_download_path=save_download_path,
            chrome_debugging_port=chrome_debugging_port,
            cdp_url=cdp_url,
            wss_url=wss_url,
            window_h=window_h,
            window_w=window_w,
        )
    )
    webui_manager.add_components("browser_settings", tab_components)

    async def close_wrapper():
        """Wrapper for handle_clear."""
        await close_browser(webui_manager)

    headless.change(close_wrapper)
    keep_browser_open.change(close_wrapper)
    disable_security.change(close_wrapper)
    use_own_browser.change(close_wrapper)
    browser_binary_path.change(close_wrapper)
    browser_user_data_dir.change(close_wrapper)
    browser_google_profile.change(close_wrapper)
    chrome_debugging_port.change(close_wrapper)
    cdp_url.change(close_wrapper)
    wss_url.change(close_wrapper)
