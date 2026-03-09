import os
import time
import json
from typing import List, Optional

import requests

_CACHE = {}

DEFAULT_TTL = int(os.getenv("OPENROUTER_MODELS_TTL", str(3600)))
DISK_CACHE_PATH = os.path.join("tmp", "webui_settings", "openrouter_models.json")


def _read_disk_cache() -> Optional[dict]:
    try:
        if os.path.exists(DISK_CACHE_PATH):
            with open(DISK_CACHE_PATH, "r") as f:
                return json.load(f)
    except Exception:
        return None
    return None


def _write_disk_cache(data: dict):
    try:
        os.makedirs(os.path.dirname(DISK_CACHE_PATH), exist_ok=True)
        with open(DISK_CACHE_PATH, "w") as f:
            json.dump(data, f)
    except Exception:
        pass


def get_models(
    base_url: Optional[str] = None,
    api_key: Optional[str] = None,
    ttl: Optional[int] = None,
    force_refresh: bool = False,
) -> List[str]:
    """Fetch model list from OpenRouter with simple caching.

    Returns list of model names (strings). Falls back to disk cache or empty list on error.
    """
    if not base_url:
        base_url = os.getenv("OPENROUTER_ENDPOINT", "https://api.openrouter.ai/v1")
    if not api_key:
        api_key = os.getenv("OPENROUTER_API_KEY", "")

    ttl = ttl or DEFAULT_TTL
    cache_entry = _CACHE.get("models")
    now = int(time.time())
    if not force_refresh and cache_entry and now - cache_entry.get("ts", 0) < ttl:
        return cache_entry.get("value", [])

    # try disk cache
    disk = _read_disk_cache()
    if not force_refresh and disk and now - disk.get("ts", 0) < ttl:
        _CACHE["models"] = disk
        return disk.get("value", [])

    # fetch from API
    try:
        url = base_url.rstrip("/") + "/models"
        headers = {"Accept": "application/json"}
        if api_key:
            headers["Authorization"] = f"Bearer {api_key}"

        resp = requests.get(url, headers=headers, timeout=10)
        resp.raise_for_status()
        data = resp.json()

        # attempt to parse model names from common shapes
        models = []
        if isinstance(data, list):
            for item in data:
                if isinstance(item, dict):
                    name = item.get("id") or item.get("name")
                    if name:
                        models.append(name)
                else:
                    models.append(str(item))
        elif isinstance(data, dict):
            if "models" in data and isinstance(data["models"], list):
                for item in data["models"]:
                    if isinstance(item, dict):
                        name = item.get("id") or item.get("name")
                        if name:
                            models.append(name)
                    else:
                        models.append(str(item))
            elif "data" in data and isinstance(data["data"], list):
                for item in data["data"]:
                    if isinstance(item, dict):
                        name = item.get("id") or item.get("name")
                        if name:
                            models.append(name)
                    else:
                        models.append(str(item))
            else:
                # fallback: collect string values
                for v in data.values():
                    if isinstance(v, str):
                        models.append(v)

        # dedupe while preserving order
        seen = set()
        out = []
        for m in models:
            if m not in seen:
                seen.add(m)
                out.append(m)

        entry = {"ts": now, "value": out}
        _CACHE["models"] = entry
        _write_disk_cache(entry)
        return out
    except Exception:
        # on failure, return disk cache if any
        if disk:
            return disk.get("value", [])
        return []
