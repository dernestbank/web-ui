import asyncio
import httpx
import subprocess
import os
import uuid
import psutil
from pathlib import Path
from tempfile import gettempdir

from playwright.async_api import Browser as PlaywrightBrowser
from playwright.async_api import (
    Playwright,
)
from browser_use.browser.browser import Browser, IN_DOCKER
from browser_use.browser.context import BrowserContextConfig
import logging

from browser_use.browser.chrome import (
    CHROME_ARGS,
    CHROME_DETERMINISTIC_RENDERING_ARGS,
    CHROME_DISABLE_SECURITY_ARGS,
    CHROME_DOCKER_ARGS,
    CHROME_HEADLESS_ARGS,
)
from browser_use.browser.utils.screen_resolution import get_screen_resolution, get_window_adjustments
import socket

from .custom_context import CustomBrowserContext

logger = logging.getLogger(__name__)


class CustomBrowser(Browser):
    @staticmethod
    def _read_tail(path: Path, max_lines: int = 12) -> str:
        try:
            if not path.exists():
                return ""
            lines = path.read_text(encoding="utf-8", errors="replace").splitlines()
            return "\n".join(lines[-max_lines:])
        except Exception:
            return ""

    async def _setup_browser(self, playwright: Playwright) -> PlaywrightBrowser:
        """Ensure own-browser mode always takes precedence over remote CDP/WSS."""
        logger.debug("CustomBrowser: using overridden _setup_browser")
        try:
            if self.config.browser_binary_path:
                if self.config.cdp_url or self.config.wss_url:
                    logger.warning(
                        "CustomBrowser: browser_binary_path is set; ignoring cdp_url/wss_url and launching own browser."
                    )
                    self.config.cdp_url = None
                    self.config.wss_url = None
                return await self._setup_user_provided_browser(playwright)

            if self.config.cdp_url:
                return await self._setup_remote_cdp_browser(playwright)
            if self.config.wss_url:
                return await self._setup_remote_wss_browser(playwright)

            if self.config.headless:
                logger.warning('⚠️ Headless mode is not recommended. Many sites will detect and block all headless browsers.')
            return await self._setup_builtin_browser(playwright)
        except Exception as e:
            logger.error(f'Failed to initialize Playwright browser: {e}')
            raise

    async def new_context(self, config: BrowserContextConfig | None = None) -> CustomBrowserContext:
        """Create a browser context"""
        browser_config = self.config.model_dump() if self.config else {}
        context_config = config.model_dump() if config else {}
        merged_config = {**browser_config, **context_config}
        return CustomBrowserContext(config=BrowserContextConfig(**merged_config), browser=self)

    async def _setup_builtin_browser(self, playwright: Playwright) -> PlaywrightBrowser:
        """Sets up and returns a Playwright Browser instance with anti-detection measures."""
        assert self.config.browser_binary_path is None, 'browser_binary_path should be None if trying to use the builtin browsers'

        # Use the configured window size from new_context_config if available
        if (
                not self.config.headless
                and hasattr(self.config, 'new_context_config')
                and hasattr(self.config.new_context_config, 'window_width')
                and hasattr(self.config.new_context_config, 'window_height')
        ):
            screen_size = {
                'width': self.config.new_context_config.window_width,
                'height': self.config.new_context_config.window_height,
            }
            offset_x, offset_y = get_window_adjustments()
        elif self.config.headless:
            screen_size = {'width': 1920, 'height': 1080}
            offset_x, offset_y = 0, 0
        else:
            screen_size = get_screen_resolution()
            offset_x, offset_y = get_window_adjustments()

        chrome_args = {
            f'--remote-debugging-port={self.config.chrome_remote_debugging_port}',
            *CHROME_ARGS,
            *(CHROME_DOCKER_ARGS if IN_DOCKER else []),
            *(CHROME_HEADLESS_ARGS if self.config.headless else []),
            *(CHROME_DISABLE_SECURITY_ARGS if self.config.disable_security else []),
            *(CHROME_DETERMINISTIC_RENDERING_ARGS if self.config.deterministic_rendering else []),
            f'--window-position={offset_x},{offset_y}',
            f'--window-size={screen_size["width"]},{screen_size["height"]}',
            *self.config.extra_browser_args,
        }

        # check if chrome remote debugging port is already taken,
        # if so remove the remote-debugging-port arg to prevent conflicts
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
            if s.connect_ex(('localhost', self.config.chrome_remote_debugging_port)) == 0:
                chrome_args.remove(f'--remote-debugging-port={self.config.chrome_remote_debugging_port}')

        browser_class = getattr(playwright, self.config.browser_class)
        args = {
            'chromium': list(chrome_args),
            'firefox': [
                *{
                    '-no-remote',
                    *self.config.extra_browser_args,
                }
            ],
            'webkit': [
                *{
                    '--no-startup-window',
                    *self.config.extra_browser_args,
                }
            ],
        }

        browser = await browser_class.launch(
            channel='chromium',  # https://github.com/microsoft/playwright/issues/33566
            headless=self.config.headless,
            args=args[self.config.browser_class],
            proxy=self.config.proxy.model_dump() if self.config.proxy else None,
            handle_sigterm=False,
            handle_sigint=False,
        )
        return browser

    async def _setup_user_provided_browser(self, playwright: Playwright) -> PlaywrightBrowser:
        """Start/reuse user browser and connect over IPv4 loopback to avoid localhost->::1 failures."""
        logger.debug("CustomBrowser: using overridden _setup_user_provided_browser")
        if not self.config.browser_binary_path:
            raise ValueError("A browser_binary_path is required")

        port = self.config.chrome_remote_debugging_port
        browser_class = getattr(playwright, self.config.browser_class)
        endpoint_v4 = f"http://127.0.0.1:{port}"

        # Fast path: if a debug instance is already up on IPv4 loopback, reuse it directly.
        try:
            async with httpx.AsyncClient() as client:
                response = await client.get(f"{endpoint_v4}/json/version", timeout=2)
                if response.status_code == 200:
                    logger.info(f"🔌  Reusing existing browser found running on {endpoint_v4}")
                    return await browser_class.connect_over_cdp(endpoint_url=endpoint_v4, timeout=20000)
        except httpx.RequestError:
            pass

        # Start Chrome similarly to upstream, but force probing/connecting over 127.0.0.1.
        provided_user_data_dir = [arg for arg in self.config.extra_browser_args if '--user-data-dir=' in arg]
        if provided_user_data_dir:
            user_data_dir = Path(provided_user_data_dir[0].split('=')[-1])
        else:
            fallback_user_data_dir = Path(gettempdir()) / 'browseruse' / 'profiles' / 'default'
            try:
                user_data_dir = (Path('~/.config') / 'browseruse' / 'profiles' / 'default').expanduser()
                user_data_dir.mkdir(parents=True, exist_ok=True)
            except Exception as e:
                logger.error(f'❌  Failed to create ~/.config/browseruse directory: {type(e).__name__}: {e}')
                user_data_dir = fallback_user_data_dir
                user_data_dir.mkdir(parents=True, exist_ok=True)

        logger.info(f'🌐  Storing Browser Profile user data dir in: {user_data_dir}')
        try:
            (user_data_dir / 'Default' / 'SingletonLock').unlink()
            self.config.extra_browser_args.append('--no-first-run')
        except (FileNotFoundError, PermissionError, OSError):
            pass

        chrome_launch_args = [
            *{
                f'--remote-debugging-port={self.config.chrome_remote_debugging_port}',
                *([f'--user-data-dir={user_data_dir.resolve()}'] if not provided_user_data_dir else []),
                *CHROME_ARGS,
                *(CHROME_DOCKER_ARGS if IN_DOCKER else []),
                *(CHROME_HEADLESS_ARGS if self.config.headless else []),
                *(CHROME_DISABLE_SECURITY_ARGS if self.config.disable_security else []),
                *(CHROME_DETERMINISTIC_RENDERING_ARGS if self.config.deterministic_rendering else []),
                *self.config.extra_browser_args,
            },
        ]

        stderr_path = Path(gettempdir()) / f"browseruse_chrome_stderr_{uuid.uuid4().hex}.log"
        with open(stderr_path, "wb") as chrome_stderr:
            chrome_sub_process = await asyncio.create_subprocess_exec(
                self.config.browser_binary_path,
                *chrome_launch_args,
                stdout=subprocess.DEVNULL,
                stderr=chrome_stderr,
            )
        self._chrome_subprocess = psutil.Process(chrome_sub_process.pid)

        # Wait until debug endpoint is reachable on IPv4.
        connected = False
        async with httpx.AsyncClient() as client:
            for _ in range(30):
                if chrome_sub_process.returncode is not None:
                    break
                try:
                    response = await client.get(f"{endpoint_v4}/json/version", timeout=1.5)
                    if response.status_code == 200:
                        connected = True
                        break
                except httpx.RequestError:
                    pass
                await asyncio.sleep(0.25)

        if not connected:
            # Ensure failed launch attempts do not keep the profile locked for retries.
            try:
                if chrome_sub_process.returncode is None:
                    proc = psutil.Process(chrome_sub_process.pid)
                    children = proc.children(recursive=True)
                    for child in children:
                        child.terminate()
                    proc.terminate()
                    _, alive = psutil.wait_procs([*children, proc], timeout=2)
                    for p in alive:
                        p.kill()
            except Exception:
                pass
            finally:
                self._chrome_subprocess = None

            stderr_tail = self._read_tail(stderr_path)
            profile_lock_hint = ""
            if "--profile-directory=" in " ".join(self.config.extra_browser_args):
                profile_lock_hint = (
                    " If this uses your normal Chrome profile, make sure all Chrome windows/processes are closed"
                    " or use a dedicated copy via --user-data-dir."
                )

            running_chrome_hint = ""
            if not stderr_tail:
                try:
                    running = 0
                    for proc in psutil.process_iter(["name", "cmdline"]):
                        if proc.pid == chrome_sub_process.pid:
                            continue
                        name = (proc.info.get("name") or "").lower()
                        cmdline = " ".join(proc.info.get("cmdline") or []).lower()
                        if "google chrome" in name or "google chrome" in cmdline:
                            running += 1
                            if running >= 1:
                                break
                    if running:
                        running_chrome_hint = (
                            " Detected running Chrome processes. On macOS, Chrome commonly exits immediately without"
                            " exposing the debug endpoint when the same user-data dir is already in use."
                            " Fully quit Chrome (not just close windows), then retry."
                        )
                except Exception:
                    pass

            permission_hint = ""
            if "Operation not permitted" in stderr_tail and "Crashpad/settings.dat" in stderr_tail:
                permission_hint = (
                    " Chrome could not access its profile files due OS/sandbox permissions."
                    " Run outside the sandbox or use a writable user-data dir."
                )

            non_default_user_data_hint = ""
            if "DevTools remote debugging requires a non-default data directory" in stderr_tail:
                non_default_user_data_hint = (
                    " Chrome blocked remote debugging on the default Chrome data directory."
                    " Use a dedicated copied user-data-dir (non-default path) and keep your"
                    " --profile-directory setting."
                )

            writable_hint = ""
            if provided_user_data_dir:
                try:
                    if not os.access(user_data_dir, os.W_OK):
                        writable_hint = f" Configured user data dir is not writable: {user_data_dir}."
                except Exception:
                    pass

            details = f" Chrome stderr tail:\n{stderr_tail}" if stderr_tail else ""
            raise RuntimeError(
                f"Failed to reach Chrome debug endpoint at {endpoint_v4}. "
                "Chrome likely exited before remote debugging became available."
                f"{profile_lock_hint}{running_chrome_hint}{permission_hint}"
                f"{non_default_user_data_hint}{writable_hint}{details}"
            )

        return await browser_class.connect_over_cdp(endpoint_url=endpoint_v4, timeout=20000)
