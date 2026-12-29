import json
import os
import tempfile
from dataclasses import asdict, dataclass


_PROVIDERS = ("lmstudio", "ollama")
_CONTEXT_PROFILES = ("compact", "balanced", "extended")
_CONTEXT_BUDGETS = {
    "compact": {
        "max_lines": 30,
        "lines_before": 5,
        "lines_after": 5,
        "sample_limit": 5,
    },
    "balanced": {
        "max_lines": 100,
        "lines_before": 10,
        "lines_after": 10,
        "sample_limit": 15,
    },
    "extended": {
        "max_lines": 200,
        "lines_before": 25,
        "lines_after": 25,
        "sample_limit": 30,
    },
}


@dataclass
class AISettings:
    enabled: bool = True
    provider: str = "lmstudio"
    lmstudio_url: str = "http://127.0.0.1:1234"
    ollama_url: str = "http://127.0.0.1:11434"
    model_id: str = ""
    context_profile: str = "balanced"
    mcp_enabled: bool = True
    mcp_host: str = "127.0.0.1"
    mcp_port: int = 8765

    def __post_init__(self):
        _validate_settings(self)


def _validate_settings(settings):
    if type(settings.enabled) is not bool:
        raise ValueError("enabled must be a boolean.")
    if settings.provider not in _PROVIDERS:
        raise ValueError("provider must be 'lmstudio' or 'ollama'.")
    if type(settings.lmstudio_url) is not str or not settings.lmstudio_url.strip():
        raise ValueError("lmstudio_url must be a non-empty string.")
    if type(settings.ollama_url) is not str or not settings.ollama_url.strip():
        raise ValueError("ollama_url must be a non-empty string.")
    if type(settings.model_id) is not str:
        raise ValueError("model_id must be a string.")
    if settings.context_profile not in _CONTEXT_PROFILES:
        raise ValueError("context_profile must be compact, balanced, or extended.")
    if type(settings.mcp_enabled) is not bool:
        raise ValueError("mcp_enabled must be a boolean.")
    if type(settings.mcp_host) is not str or not settings.mcp_host.strip():
        raise ValueError("mcp_host must be a non-empty string.")
    if type(settings.mcp_port) is not int or not 1 <= settings.mcp_port <= 65535:
        raise ValueError("mcp_port must be an integer between 1 and 65535.")


def _validate_path(path):
    if path is None or not os.fspath(path).strip():
        raise ValueError("A settings file path is required.")
    return os.fspath(path)


def load_ai_settings(path):
    """Load AI settings, falling back to defaults for missing or invalid JSON."""
    path = _validate_path(path)
    try:
        with open(path, encoding="utf-8") as settings_file:
            data = json.load(settings_file)
        if not isinstance(data, dict):
            return AISettings()
        return AISettings(**data)
    except FileNotFoundError:
        return AISettings()
    except (json.JSONDecodeError, UnicodeDecodeError, TypeError, ValueError):
        return AISettings()


def save_ai_settings(settings, path):
    """Atomically save validated settings as readable UTF-8 JSON."""
    path = _validate_path(path)
    if not isinstance(settings, AISettings):
        raise ValueError("settings must be an AISettings instance.")
    _validate_settings(settings)

    directory = os.path.dirname(os.path.abspath(path))
    os.makedirs(directory, exist_ok=True)
    temporary_path = None
    try:
        with tempfile.NamedTemporaryFile(
            mode="w",
            encoding="utf-8",
            dir=directory,
            prefix=".ai-settings-",
            suffix=".tmp",
            delete=False,
        ) as settings_file:
            temporary_path = settings_file.name
            json.dump(asdict(settings), settings_file, indent=2, ensure_ascii=False)
            settings_file.write("\n")
        os.replace(temporary_path, path)
    finally:
        if temporary_path and os.path.exists(temporary_path):
            os.unlink(temporary_path)


def get_context_budget(profile):
    """Return the context limits for a named profile."""
    if not isinstance(profile, str) or profile not in _CONTEXT_BUDGETS:
        raise ValueError("Unknown context profile: {!r}.".format(profile))
    return dict(_CONTEXT_BUDGETS[profile])
