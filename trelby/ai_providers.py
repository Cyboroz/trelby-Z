# -*- coding: utf-8 -*-
"""Synchronous local LLM clients; call them on a worker to keep the GUI responsive."""

import json
import math
import urllib.error
import urllib.request
from dataclasses import dataclass


DEFAULT_LMSTUDIO_URL = "http://127.0.0.1:1234"
DEFAULT_OLLAMA_URL = "http://127.0.0.1:11434"
DISCOVERY_TIMEOUT = 2.0
REQUEST_TIMEOUT = 60.0


@dataclass
class ModelInfo:
    id: str
    provider: str
    loaded: bool = False
    size_bytes: int | None = None
    details: str = ""
    instance_id: str | None = None


@dataclass
class ProviderStatus:
    provider: str
    base_url: str
    reachable: bool
    models: list[ModelInfo]
    error: str | None = None


def _validate_timeout(timeout):
    if (
        isinstance(timeout, bool)
        or not isinstance(timeout, (int, float))
        or not math.isfinite(timeout)
        or timeout <= 0
    ):
        raise ValueError("timeout must be a positive finite number.")


def _base_url(base_url):
    if not isinstance(base_url, str) or not base_url.strip():
        raise ValueError("base_url must be a non-empty string.")
    return base_url.strip().rstrip("/")


def _model_id(model_id):
    if not isinstance(model_id, str) or not model_id.strip():
        raise ValueError("model_id must be a non-empty string.")
    return model_id.strip()


def _request_json(base_url, path, method="GET", payload=None, timeout=REQUEST_TIMEOUT):
    _validate_timeout(timeout)
    url = _base_url(base_url) + path
    data = None
    headers = {}
    if payload is not None:
        try:
            data = json.dumps(payload, ensure_ascii=False, allow_nan=False).encode(
                "utf-8"
            )
        except (TypeError, ValueError) as exc:
            raise ValueError("Request payload must contain valid JSON values.") from exc
        headers["Content-Type"] = "application/json"

    request = urllib.request.Request(
        url,
        data=data,
        headers=headers,
        method=method,
    )
    try:
        response = urllib.request.urlopen(request, timeout=timeout)
        try:
            response_body = response.read()
        finally:
            close = getattr(response, "close", None)
            if close:
                close()
    except urllib.error.HTTPError as exc:
        try:
            body = exc.read().decode("utf-8", errors="replace").strip()
        except OSError:
            body = ""
        detail = " {}".format(body) if body else ""
        raise RuntimeError(
            "{} {} returned HTTP {}.{}".format(method, url, exc.code, detail)
        ) from exc
    except (urllib.error.URLError, OSError, TimeoutError, ValueError) as exc:
        raise RuntimeError("{} {} failed: {}".format(method, url, exc)) from exc

    if not response_body:
        return {}
    try:
        if isinstance(response_body, bytes):
            response_body = response_body.decode("utf-8")
        return json.loads(response_body)
    except (UnicodeDecodeError, json.JSONDecodeError, TypeError) as exc:
        raise RuntimeError("{} {} returned invalid JSON.".format(method, url)) from exc


def _model_size(model):
    size = model.get("size_bytes", model.get("size"))
    if type(size) is int and size >= 0:
        return size
    return None


def _model_details(model):
    details = model.get("details", model.get("display_name", ""))
    if isinstance(details, str):
        return details
    if details is None:
        return ""
    try:
        return json.dumps(details, ensure_ascii=False, sort_keys=True)
    except (TypeError, ValueError):
        return str(details)


def _lmstudio_models(data, default_loaded=False):
    if isinstance(data, dict):
        models = data.get("models", data.get("data"))
    else:
        models = data
    if not isinstance(models, list):
        raise RuntimeError("LM Studio returned a model list in an unknown format.")

    results = []
    for model in models:
        if not isinstance(model, dict):
            raise RuntimeError("LM Studio returned an invalid model entry.")
        model_id = model.get("id") or model.get("key") or model.get("model")
        if not isinstance(model_id, str) or not model_id:
            raise RuntimeError("LM Studio returned a model without an id.")

        if isinstance(model.get("loaded_instances"), list):
            loaded_instances = model["loaded_instances"]
            loaded = bool(loaded_instances)
            instance_id = next(
                (
                    instance["id"].strip()
                    for instance in loaded_instances
                    if isinstance(instance, dict)
                    and isinstance(instance.get("id"), str)
                    and instance["id"].strip()
                ),
                None,
            )
        elif "loaded" in model:
            loaded = bool(model["loaded"])
            instance_id = None
        elif isinstance(model.get("state"), str):
            loaded = model["state"].casefold() in ("loaded", "active", "running")
            instance_id = None
        else:
            loaded = default_loaded
            instance_id = None

        results.append(
            ModelInfo(
                id=model_id,
                provider="lmstudio",
                loaded=loaded,
                size_bytes=_model_size(model),
                details=_model_details(model),
                instance_id=instance_id,
            )
        )
    return results


def list_lmstudio_models(base_url=DEFAULT_LMSTUDIO_URL, timeout=DISCOVERY_TIMEOUT):
    errors = []
    for path, default_loaded in (
        ("/api/v1/models", False),
        ("/v1/models", True),
    ):
        try:
            response = _request_json(base_url, path, timeout=timeout)
            return _lmstudio_models(response, default_loaded=default_loaded)
        except RuntimeError as exc:
            errors.append("{}: {}".format(path, exc))

    raise RuntimeError("Could not list LM Studio models. {}".format("; ".join(errors)))


def load_lmstudio_model(
    base_url, model_id, context_length=None, timeout=REQUEST_TIMEOUT
):
    model_id = _model_id(model_id)
    payload = {"model": model_id}
    if context_length is not None:
        if type(context_length) is not int or context_length <= 0:
            raise ValueError("context_length must be a positive integer.")
        payload["context_length"] = context_length
    return _request_json(
        base_url,
        "/api/v1/models/load",
        method="POST",
        payload=payload,
        timeout=timeout,
    )


def unload_lmstudio_model(
    base_url,
    model_id,
    instance_id=None,
    timeout=REQUEST_TIMEOUT,
):
    model_id = _model_id(model_id)
    _validate_timeout(timeout)
    if instance_id is None:
        models = list_lmstudio_models(
            base_url,
            timeout=min(timeout, DISCOVERY_TIMEOUT),
        )
        matching_model = next(
            (
                model
                for model in models
                if model.id == model_id and model.loaded and model.instance_id
            ),
            None,
        )
        if matching_model is None:
            raise RuntimeError(
                "LM Studio model {!r} is not loaded or has no active "
                "instance id.".format(model_id)
            )
        instance_id = matching_model.instance_id
    elif not isinstance(instance_id, str) or not instance_id.strip():
        raise ValueError("instance_id must be a non-empty string.")

    return _request_json(
        base_url,
        "/api/v1/models/unload",
        method="POST",
        payload={"instance_id": instance_id.strip()},
        timeout=timeout,
    )


def _validate_prompt(prompt, label):
    if not isinstance(prompt, str):
        raise ValueError("{} must be a string.".format(label))


def _validate_temperature(temperature):
    if (
        isinstance(temperature, bool)
        or not isinstance(temperature, (int, float))
        or not math.isfinite(temperature)
    ):
        raise ValueError("temperature must be a finite number.")


def generate_lmstudio(
    base_url,
    model_id,
    system_prompt,
    user_prompt,
    temperature=0.7,
    max_tokens=None,
    timeout=REQUEST_TIMEOUT,
):
    model_id = _model_id(model_id)
    _validate_prompt(system_prompt, "system_prompt")
    _validate_prompt(user_prompt, "user_prompt")
    _validate_temperature(temperature)

    payload = {
        "model": model_id,
        "messages": [
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": user_prompt},
        ],
        "temperature": temperature,
    }
    if max_tokens is not None:
        if type(max_tokens) is not int or max_tokens <= 0:
            raise ValueError("max_tokens must be a positive integer.")
        payload["max_tokens"] = max_tokens

    response = _request_json(
        base_url,
        "/v1/chat/completions",
        method="POST",
        payload=payload,
        timeout=timeout,
    )
    try:
        content = response["choices"][0]["message"]["content"]
    except (KeyError, IndexError, TypeError) as exc:
        raise RuntimeError("LM Studio returned an invalid chat response.") from exc
    if not isinstance(content, str):
        raise RuntimeError("LM Studio returned non-text chat content.")
    return content


def _ollama_model_name(model):
    return model.get("name") or model.get("model")


def list_ollama_models(base_url=DEFAULT_OLLAMA_URL, timeout=DISCOVERY_TIMEOUT):
    tags_response = _request_json(base_url, "/api/tags", timeout=timeout)
    ps_response = _request_json(base_url, "/api/ps", timeout=timeout)
    tagged_models = tags_response.get("models") if isinstance(tags_response, dict) else None
    loaded_models = ps_response.get("models") if isinstance(ps_response, dict) else None
    if not isinstance(tagged_models, list) or not isinstance(loaded_models, list):
        raise RuntimeError("Ollama returned an invalid model list.")

    loaded_ids = set()
    loaded_sizes = {}
    for model in loaded_models:
        if not isinstance(model, dict):
            raise RuntimeError("Ollama returned an invalid loaded model entry.")
        name = _ollama_model_name(model)
        if not isinstance(name, str) or not name:
            raise RuntimeError("Ollama returned a loaded model without a name.")
        loaded_ids.add(name)
        loaded_sizes[name] = _model_size(model)

    results = []
    for model in tagged_models:
        if not isinstance(model, dict):
            raise RuntimeError("Ollama returned an invalid model entry.")
        model_id = _ollama_model_name(model)
        if not isinstance(model_id, str) or not model_id:
            raise RuntimeError("Ollama returned a model without a name.")
        results.append(
            ModelInfo(
                id=model_id,
                provider="ollama",
                loaded=model_id in loaded_ids,
                size_bytes=_model_size(model)
                if _model_size(model) is not None
                else loaded_sizes.get(model_id),
                details=_model_details(model),
            )
        )
    return results


def load_ollama_model(
    base_url,
    model_id,
    keep_alive="10m",
    timeout=REQUEST_TIMEOUT,
):
    return _request_json(
        base_url,
        "/api/generate",
        method="POST",
        payload={
            "model": _model_id(model_id),
            "prompt": "",
            "keep_alive": keep_alive,
            "stream": False,
        },
        timeout=timeout,
    )


def unload_ollama_model(base_url, model_id, timeout=REQUEST_TIMEOUT):
    return load_ollama_model(
        base_url,
        model_id,
        keep_alive=0,
        timeout=timeout,
    )


def generate_ollama(
    base_url,
    model_id,
    system_prompt,
    user_prompt,
    temperature=0.7,
    num_ctx=None,
    timeout=REQUEST_TIMEOUT,
):
    model_id = _model_id(model_id)
    _validate_prompt(system_prompt, "system_prompt")
    _validate_prompt(user_prompt, "user_prompt")
    _validate_temperature(temperature)

    options = {"temperature": temperature}
    if num_ctx is not None:
        if type(num_ctx) is not int or num_ctx <= 0:
            raise ValueError("num_ctx must be a positive integer.")
        options["num_ctx"] = num_ctx

    response = _request_json(
        base_url,
        "/api/chat",
        method="POST",
        payload={
            "model": model_id,
            "messages": [
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": user_prompt},
            ],
            "stream": False,
            "options": options,
        },
        timeout=timeout,
    )
    try:
        content = response["message"]["content"]
    except (KeyError, TypeError) as exc:
        raise RuntimeError("Ollama returned an invalid chat response.") from exc
    if not isinstance(content, str):
        raise RuntimeError("Ollama returned non-text chat content.")
    return content


def _canonical_provider(provider):
    if not isinstance(provider, str):
        raise ValueError("provider must be 'lmstudio' or 'ollama'.")
    normalized = provider.strip().casefold().replace("-", "").replace("_", "")
    if normalized in ("lmstudio", "lm studio"):
        return "lmstudio"
    if normalized == "ollama":
        return "ollama"
    raise ValueError("Unknown LLM provider: {!r}.".format(provider))


def load_model(provider, base_url, model_id, **kwargs):
    provider = _canonical_provider(provider)
    if provider == "lmstudio":
        return load_lmstudio_model(base_url, model_id, **kwargs)
    return load_ollama_model(base_url, model_id, **kwargs)


def unload_model(provider, base_url, model_id, **kwargs):
    provider = _canonical_provider(provider)
    if provider == "lmstudio":
        return unload_lmstudio_model(base_url, model_id, **kwargs)
    return unload_ollama_model(base_url, model_id, **kwargs)


def generate_text(
    provider,
    base_url,
    model_id,
    system_prompt,
    user_prompt,
    **kwargs,
):
    provider = _canonical_provider(provider)
    if provider == "lmstudio":
        return generate_lmstudio(
            base_url,
            model_id,
            system_prompt,
            user_prompt,
            **kwargs,
        )
    return generate_ollama(
        base_url,
        model_id,
        system_prompt,
        user_prompt,
        **kwargs,
    )


def discover_providers(
    lmstudio_url=DEFAULT_LMSTUDIO_URL,
    ollama_url=DEFAULT_OLLAMA_URL,
    timeout=DISCOVERY_TIMEOUT,
):
    statuses = []
    for provider, base_url, list_models in (
        ("lmstudio", lmstudio_url, list_lmstudio_models),
        ("ollama", ollama_url, list_ollama_models),
    ):
        try:
            models = list_models(base_url, timeout=timeout)
        except Exception as exc:
            statuses.append(
                ProviderStatus(
                    provider=provider,
                    base_url=base_url,
                    reachable=False,
                    models=[],
                    error=str(exc) or exc.__class__.__name__,
                )
            )
        else:
            statuses.append(
                ProviderStatus(
                    provider=provider,
                    base_url=base_url,
                    reachable=True,
                    models=models,
                )
            )
    return statuses
