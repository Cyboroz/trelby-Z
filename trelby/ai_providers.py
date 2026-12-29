# -*- coding: utf-8 -*-
"""Synchronous local LLM clients; call them on a worker to keep the GUI responsive."""

import json
import math
import queue
import re
import threading
import time
import urllib.error
import urllib.request
from dataclasses import dataclass
from urllib.parse import urlsplit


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
    context_length: int | None = None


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
    base_url = base_url.strip().rstrip("/")
    parsed_url = urlsplit(base_url)
    if (
        parsed_url.scheme not in ("http", "https")
        or not parsed_url.netloc
        or parsed_url.username is not None
        or parsed_url.password is not None
        or parsed_url.query
        or parsed_url.fragment
    ):
        raise ValueError(
            "base_url must be an HTTP or HTTPS URL without embedded credentials."
        )
    return base_url


def _model_id(model_id):
    if not isinstance(model_id, str) or not model_id.strip():
        raise ValueError("model_id must be a non-empty string.")
    return model_id.strip()


def _redact_secrets(message, sensitive_values):
    for value in sensitive_values:
        if isinstance(value, str) and value:
            message = message.replace(value, "[REDACTED]")
    return message


def _has_secrets(sensitive_values):
    return any(isinstance(value, str) and value for value in sensitive_values)


def _request_json(
    base_url,
    path,
    method="GET",
    payload=None,
    timeout=REQUEST_TIMEOUT,
    headers=None,
    sensitive_values=(),
):
    _validate_timeout(timeout)
    url = _base_url(base_url) + path
    data = None
    request_headers = dict(headers or {})
    if payload is not None:
        try:
            data = json.dumps(payload, ensure_ascii=False, allow_nan=False).encode(
                "utf-8"
            )
        except (TypeError, ValueError) as exc:
            raise ValueError("Request payload must contain valid JSON values.") from exc
        request_headers["Content-Type"] = "application/json"

    request = urllib.request.Request(
        url,
        data=data,
        headers=request_headers,
        method=method,
    )
    has_secrets = _has_secrets(sensitive_values)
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
        body = _redact_secrets(body, sensitive_values)
        detail = " {}".format(body) if body else ""
        raise RuntimeError(
            "{} {} returned HTTP {}.{}".format(method, url, exc.code, detail)
        ) from (None if has_secrets else exc)
    except (urllib.error.URLError, OSError, TimeoutError, ValueError) as exc:
        message = _redact_secrets(str(exc), sensitive_values)
        raise RuntimeError("{} {} failed: {}".format(method, url, message)) from (
            None if has_secrets else exc
        )
    except Exception as exc:
        if not has_secrets:
            raise
        message = _redact_secrets(str(exc), sensitive_values)
        raise RuntimeError("{} {} failed: {}".format(method, url, message)) from None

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


def _context_length(model):
    if not isinstance(model, dict):
        return None
    for key in ("context_length", "max_context_length", "num_ctx"):
        value = model.get(key)
        if type(value) is int and value > 0:
            return value
        if isinstance(value, str) and value.isdigit() and int(value) > 0:
            return int(value)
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
                context_length=_context_length(model),
            )
        )
    return results


def _openai_compatible_models(data):
    models = data.get("data", data.get("models")) if isinstance(data, dict) else data
    if not isinstance(models, list):
        raise RuntimeError("OpenAI-Compatible returned an invalid model list.")
    results = []
    for model in models:
        if not isinstance(model, dict):
            raise RuntimeError("OpenAI-Compatible returned an invalid model entry.")
        model_id = model.get("id") or model.get("name")
        if not isinstance(model_id, str) or not model_id:
            raise RuntimeError("OpenAI-Compatible returned a model without an id.")
        results.append(
            ModelInfo(
                id=model_id,
                provider="openai_compatible",
                details=_model_details(model),
                context_length=_context_length(model),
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


def _authorization_headers(api_key):
    if api_key is None:
        return {}
    if not isinstance(api_key, str):
        raise ValueError("api_key must be a string.")
    if not api_key:
        return {}
    try:
        api_key.encode("ascii")
    except UnicodeEncodeError:
        raise ValueError("api_key must contain only ASCII characters.") from None
    if any(ord(character) < 32 or ord(character) == 127 for character in api_key):
        raise ValueError("api_key contains invalid header characters.")
    return {"Authorization": "Bearer {}".format(api_key)}


def list_openai_compatible_models(
    base_url,
    api_key="",
    timeout=DISCOVERY_TIMEOUT,
):
    headers = _authorization_headers(api_key)
    response = _request_json(
        base_url,
        "/models",
        timeout=timeout,
        headers=headers,
        sensitive_values=(api_key,),
    )
    return _openai_compatible_models(response)


def _ollama_context_length(data):
    if not isinstance(data, dict):
        return None
    model_info = data.get("model_info")
    if isinstance(model_info, dict):
        for key, value in model_info.items():
            if (
                isinstance(key, str)
                and (
                    key.casefold() == "context_length"
                    or key.casefold().endswith(".context_length")
                )
            ):
                if type(value) is int and value > 0:
                    return value
                if isinstance(value, str) and value.isdigit() and int(value) > 0:
                    return int(value)

    parameters = data.get("parameters")
    if isinstance(parameters, dict):
        return _context_length(parameters)
    if isinstance(parameters, str):
        match = re.search(
            r"(?im)^\s*(?:num_ctx|context_length)\s+(\d+)\s*$",
            parameters,
        )
        if match:
            return int(match.group(1))
    return None


def fetch_model_context_length(
    provider,
    base_url,
    model_id,
    api_key="",
    timeout=DISCOVERY_TIMEOUT,
):
    """Fetch optional model context metadata; missing metadata returns None."""
    provider = _canonical_provider(provider)
    base_url = _base_url(base_url)
    model_id = _model_id(model_id)
    _validate_timeout(timeout)
    try:
        if provider == "ollama":
            response = _request_json(
                base_url,
                "/api/show",
                method="POST",
                payload={"model": model_id},
                timeout=timeout,
            )
            return _ollama_context_length(response)
        if provider == "lmstudio":
            models = list_lmstudio_models(base_url, timeout=timeout)
        else:
            models = list_openai_compatible_models(
                base_url,
                api_key=api_key,
                timeout=timeout,
            )
    except RuntimeError:
        return None

    return next(
        (
            model.context_length
            for model in models
            if model.id == model_id
        ),
        None,
    )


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
    _validate_finite_number(temperature, "temperature")


def _validate_finite_number(value, label):
    if (
        isinstance(value, bool)
        or not isinstance(value, (int, float))
        or not math.isfinite(value)
    ):
        raise ValueError("{} must be a finite number.".format(label))


def generate_lmstudio(
    base_url,
    model_id,
    system_prompt,
    user_prompt,
    temperature=0.7,
    max_tokens=None,
    timeout=REQUEST_TIMEOUT,
    frequency_penalty=None,
    use_server_defaults=False,
):
    model_id = _model_id(model_id)
    _validate_prompt(system_prompt, "system_prompt")
    _validate_prompt(user_prompt, "user_prompt")
    _validate_temperature(temperature)
    if type(use_server_defaults) is not bool:
        raise ValueError("use_server_defaults must be a boolean.")

    payload = {
        "model": model_id,
        "messages": [
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": user_prompt},
        ],
    }
    if not use_server_defaults:
        payload["temperature"] = temperature
    if max_tokens is not None:
        if type(max_tokens) is not int or max_tokens <= 0:
            raise ValueError("max_tokens must be a positive integer.")
        payload["max_tokens"] = max_tokens
    if frequency_penalty is not None and not use_server_defaults:
        _validate_finite_number(frequency_penalty, "frequency_penalty")
        payload["frequency_penalty"] = frequency_penalty

    response = _request_json(
        base_url,
        "/v1/chat/completions",
        method="POST",
        payload=payload,
        timeout=timeout,
    )
    try:
        choice = response["choices"][0]
        message = choice["message"]
        content = message["content"]
    except (KeyError, IndexError, TypeError) as exc:
        raise RuntimeError("LM Studio returned an invalid chat response.") from exc
    if not isinstance(content, str):
        raise RuntimeError("LM Studio returned non-text chat content.")
    if (
        not content.strip()
        and choice.get("finish_reason") == "length"
        and message.get("reasoning_content")
    ):
        raise RuntimeError(
            "LM Studio exhausted max_tokens during reasoning "
            "(finish_reason='length') without producing response content."
        )
    return content


def generate_openai_compatible(
    base_url,
    model_id,
    system_prompt,
    user_prompt,
    api_key="",
    temperature=0.7,
    max_tokens=None,
    timeout=REQUEST_TIMEOUT,
    use_server_defaults=False,
):
    model_id = _model_id(model_id)
    _validate_prompt(system_prompt, "system_prompt")
    _validate_prompt(user_prompt, "user_prompt")
    _validate_temperature(temperature)
    if type(use_server_defaults) is not bool:
        raise ValueError("use_server_defaults must be a boolean.")
    if max_tokens is not None and (type(max_tokens) is not int or max_tokens <= 0):
        raise ValueError("max_tokens must be a positive integer.")

    payload = {
        "model": model_id,
        "messages": [
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": user_prompt},
        ],
    }
    if not use_server_defaults:
        payload["temperature"] = temperature
    if max_tokens is not None:
        payload["max_tokens"] = max_tokens

    response = _request_json(
        base_url,
        "/chat/completions",
        method="POST",
        payload=payload,
        timeout=timeout,
        headers=_authorization_headers(api_key),
        sensitive_values=(api_key,),
    )
    try:
        content = response["choices"][0]["message"]["content"]
    except (KeyError, IndexError, TypeError) as exc:
        raise RuntimeError(
            "OpenAI-Compatible returned an invalid chat response."
        ) from exc
    if not isinstance(content, str):
        raise RuntimeError("OpenAI-Compatible returned non-text chat content.")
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
    max_tokens=None,
    use_server_defaults=False,
):
    model_id = _model_id(model_id)
    _validate_prompt(system_prompt, "system_prompt")
    _validate_prompt(user_prompt, "user_prompt")
    _validate_temperature(temperature)
    if type(use_server_defaults) is not bool:
        raise ValueError("use_server_defaults must be a boolean.")

    options = {}
    if not use_server_defaults:
        options["temperature"] = temperature
    if num_ctx is not None:
        if type(num_ctx) is not int or num_ctx <= 0:
            raise ValueError("num_ctx must be a positive integer.")
        if not use_server_defaults:
            options["num_ctx"] = num_ctx
    if max_tokens is not None:
        if type(max_tokens) is not int or max_tokens <= 0:
            raise ValueError("max_tokens must be a positive integer.")
        options["num_predict"] = max_tokens

    payload = {
        "model": model_id,
        "messages": [
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": user_prompt},
        ],
        "stream": False,
    }
    if options:
        payload["options"] = options
    response = _request_json(
        base_url,
        "/api/chat",
        method="POST",
        payload=payload,
        timeout=timeout,
    )
    try:
        content = response["message"]["content"]
    except (KeyError, TypeError) as exc:
        raise RuntimeError("Ollama returned an invalid chat response.") from exc
    if not isinstance(content, str):
        raise RuntimeError("Ollama returned non-text chat content.")
    return content


def _read_stream_lines(response, idle_timeout, cancel_event):
    events = queue.Queue()

    def read_response():
        try:
            for line in response:
                events.put(("line", line))
        except Exception as exc:
            events.put(("error", exc))
        else:
            events.put(("eof", None))

    reader = threading.Thread(target=read_response, daemon=True)
    reader.start()
    last_activity = time.monotonic()

    while True:
        if cancel_event is not None and cancel_event.is_set():
            response.close()
            raise RuntimeError("Generation cancelled.")

        remaining = idle_timeout - (time.monotonic() - last_activity)
        if remaining <= 0:
            response.close()
            raise TimeoutError(
                "No streaming data received within the idle timeout."
            )

        try:
            event, value = events.get(timeout=min(0.1, remaining))
        except queue.Empty:
            continue

        if event == "line":
            last_activity = time.monotonic()
            yield value
        elif event == "error":
            if isinstance(value, TimeoutError):
                raise TimeoutError(
                    "No streaming data received within the idle timeout."
                ) from value
            raise RuntimeError("The streaming response could not be read.") from value
        else:
            return


def _open_stream(request, idle_timeout, sensitive_values=()):
    has_secrets = _has_secrets(sensitive_values)
    try:
        return urllib.request.urlopen(request, timeout=idle_timeout)
    except urllib.error.HTTPError as exc:
        try:
            body = exc.read().decode("utf-8", errors="replace").strip()
        except OSError:
            body = ""
        body = _redact_secrets(body, sensitive_values)
        detail = " {}".format(body) if body else ""
        raise RuntimeError(
            "POST {} returned HTTP {}.{}".format(
                request.full_url,
                exc.code,
                detail,
            )
        ) from (None if has_secrets else exc)
    except (urllib.error.URLError, OSError, TimeoutError, ValueError) as exc:
        message = _redact_secrets(str(exc), sensitive_values)
        raise RuntimeError(
            "POST {} failed: {}".format(request.full_url, message)
        ) from (None if has_secrets else exc)
    except Exception as exc:
        if not has_secrets:
            raise
        message = _redact_secrets(str(exc), sensitive_values)
        raise RuntimeError(
            "POST {} failed: {}".format(request.full_url, message)
        ) from None


def _stream_payload(
    model_id,
    system_prompt,
    user_prompt,
    temperature,
    max_tokens,
    use_server_defaults=False,
):
    payload = {
        "model": model_id,
        "messages": [
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": user_prompt},
        ],
        "stream": True,
    }
    if not use_server_defaults:
        payload["temperature"] = temperature
    if max_tokens is not None:
        if type(max_tokens) is not int or max_tokens <= 0:
            raise ValueError("max_tokens must be a positive integer.")
        payload["max_tokens"] = max_tokens
    return payload


def _decode_stream_line(line):
    if isinstance(line, bytes):
        return line.decode("utf-8", errors="replace").strip()
    if isinstance(line, str):
        return line.strip()
    raise RuntimeError("The streaming response contained a non-text line.")


def _lmstudio_stream(
    base_url,
    model_id,
    system_prompt,
    user_prompt,
    temperature,
    max_tokens,
    idle_timeout,
    cancel_event,
    on_progress,
    frequency_penalty,
    api_key="",
    use_server_defaults=False,
    endpoint="/v1/chat/completions",
    provider_name="LM Studio",
):
    payload = _stream_payload(
        model_id,
        system_prompt,
        user_prompt,
        temperature,
        max_tokens,
        use_server_defaults,
    )
    if frequency_penalty is not None and not use_server_defaults:
        _validate_finite_number(frequency_penalty, "frequency_penalty")
        payload["frequency_penalty"] = frequency_penalty

    headers = {"Content-Type": "application/json"}
    headers.update(_authorization_headers(api_key))
    request = urllib.request.Request(
        _base_url(base_url) + endpoint,
        data=json.dumps(payload, ensure_ascii=False, allow_nan=False).encode("utf-8"),
        headers=headers,
        method="POST",
    )
    response = _open_stream(request, idle_timeout, sensitive_values=(api_key,))
    content_parts = []
    reasoning_parts = []
    finish_reason = None
    response_model = None

    def report_progress(message):
        if on_progress is None:
            return
        if response_model and response_model != model_id:
            message = (
                "Modello {} effettivo: {} (selezionato: {}). {}"
            ).format(provider_name, response_model, model_id, message)
        on_progress(message)

    try:
        for raw_line in _read_stream_lines(response, idle_timeout, cancel_event):
            line = _decode_stream_line(raw_line)
            if not line or line.startswith(":") or not line.startswith("data:"):
                continue
            data = line[len("data:") :].strip()
            if data == "[DONE]":
                break
            try:
                chunk = json.loads(data)
            except json.JSONDecodeError as exc:
                raise RuntimeError(
                    "{} returned invalid streaming JSON.".format(provider_name)
                ) from exc
            if not isinstance(chunk, dict):
                raise RuntimeError(
                    "{} returned an invalid streaming event.".format(provider_name)
                )

            model = chunk.get("model")
            if isinstance(model, str) and model:
                response_model = model
            try:
                choice = chunk["choices"][0]
                delta = choice.get("delta", {})
            except (KeyError, IndexError, TypeError) as exc:
                raise RuntimeError(
                    "{} returned an invalid streaming event.".format(provider_name)
                ) from exc
            if not isinstance(delta, dict):
                raise RuntimeError(
                    "{} returned an invalid streaming delta.".format(provider_name)
                )

            reasoning = delta.get("reasoning_content")
            if isinstance(reasoning, str) and reasoning:
                reasoning_parts.append(reasoning)
            content = delta.get("content")
            if isinstance(content, str) and content:
                content_parts.append(content)
            finish_reason = choice.get("finish_reason") or finish_reason

            if reasoning_parts and not content_parts:
                report_progress(
                    "Ragionamento in corso... ({} caratteri)".format(
                        sum(map(len, reasoning_parts))
                    )
                )
            elif content_parts:
                report_progress(
                    "Scrittura in corso... ({} caratteri)".format(
                        sum(map(len, content_parts))
                    )
                )

        content = "".join(content_parts)
        if (
            not content.strip()
            and finish_reason == "length"
            and reasoning_parts
        ):
            raise RuntimeError(
                "{} exhausted max_tokens during reasoning "
                "(finish_reason='length') without producing response content."
                .format(provider_name)
            )
        if not content.strip():
            raise RuntimeError(
                "{} returned no response content.".format(provider_name)
            )
        report_progress("Generazione completata.")
        return content
    finally:
        response.close()


def _ollama_stream(
    base_url,
    model_id,
    system_prompt,
    user_prompt,
    temperature,
    max_tokens,
    idle_timeout,
    cancel_event,
    on_progress,
    num_ctx,
    use_server_defaults=False,
):
    options = {}
    if not use_server_defaults:
        options["temperature"] = temperature
    if max_tokens is not None:
        if type(max_tokens) is not int or max_tokens <= 0:
            raise ValueError("max_tokens must be a positive integer.")
        options["num_predict"] = max_tokens
    if num_ctx is not None:
        if type(num_ctx) is not int or num_ctx <= 0:
            raise ValueError("num_ctx must be a positive integer.")
        if not use_server_defaults:
            options["num_ctx"] = num_ctx

    payload = {
        "model": model_id,
        "messages": [
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": user_prompt},
        ],
        "stream": True,
    }
    if options:
        payload["options"] = options
    request = urllib.request.Request(
        _base_url(base_url) + "/api/chat",
        data=json.dumps(payload, ensure_ascii=False, allow_nan=False).encode("utf-8"),
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    response = _open_stream(request, idle_timeout)
    content_parts = []
    response_model = None

    try:
        for raw_line in _read_stream_lines(response, idle_timeout, cancel_event):
            line = _decode_stream_line(raw_line)
            if not line:
                continue
            try:
                chunk = json.loads(line)
                message = chunk["message"]
                content = message.get("content", "")
            except (json.JSONDecodeError, KeyError, TypeError) as exc:
                raise RuntimeError("Ollama returned invalid streaming JSON.") from exc
            model = chunk.get("model")
            if isinstance(model, str) and model:
                response_model = model
            if isinstance(content, str) and content:
                content_parts.append(content)
                if on_progress is not None:
                    warning = (
                        "Modello Ollama effettivo: {} (selezionato: {}). ".format(
                            response_model,
                            model_id,
                        )
                        if response_model and response_model != model_id
                        else ""
                    )
                    on_progress(
                        warning
                        + "Scrittura in corso... ({} caratteri)".format(
                            sum(map(len, content_parts))
                        )
                    )

        content = "".join(content_parts)
        if not content.strip():
            raise RuntimeError("Ollama returned no response content.")
        return content
    finally:
        response.close()


def generate_text_stream(
    provider,
    base_url,
    model_id,
    system_prompt,
    user_prompt,
    temperature=0.7,
    max_tokens=None,
    idle_timeout=15.0,
    cancel_event=None,
    on_progress=None,
    frequency_penalty=None,
    num_ctx=None,
    api_key="",
    use_server_defaults=False,
):
    """Generate text from a local provider, stopping only after stream inactivity."""
    provider = _canonical_provider(provider)
    model_id = _model_id(model_id)
    _validate_prompt(system_prompt, "system_prompt")
    _validate_prompt(user_prompt, "user_prompt")
    _validate_temperature(temperature)
    _validate_timeout(idle_timeout)
    if type(use_server_defaults) is not bool:
        raise ValueError("use_server_defaults must be a boolean.")
    if cancel_event is not None and not callable(
        getattr(cancel_event, "is_set", None)
    ):
        raise ValueError("cancel_event must provide is_set().")
    if on_progress is not None and not callable(on_progress):
        raise ValueError("on_progress must be callable.")
    if cancel_event is not None and cancel_event.is_set():
        raise RuntimeError("Generation cancelled.")

    if provider == "lmstudio":
        return _lmstudio_stream(
            base_url,
            model_id,
            system_prompt,
            user_prompt,
            temperature,
            max_tokens,
            idle_timeout,
            cancel_event,
            on_progress,
            frequency_penalty,
            use_server_defaults=use_server_defaults,
        )
    if provider == "openai_compatible":
        return _lmstudio_stream(
            base_url,
            model_id,
            system_prompt,
            user_prompt,
            temperature,
            max_tokens,
            idle_timeout,
            cancel_event,
            on_progress,
            frequency_penalty,
            api_key=api_key,
            use_server_defaults=use_server_defaults,
            endpoint="/chat/completions",
            provider_name="OpenAI-Compatible",
        )
    return _ollama_stream(
        base_url,
        model_id,
        system_prompt,
        user_prompt,
        temperature,
        max_tokens,
        idle_timeout,
        cancel_event,
        on_progress,
        num_ctx,
        use_server_defaults,
    )


def _canonical_provider(provider):
    if not isinstance(provider, str):
        raise ValueError(
            "provider must be 'lmstudio', 'ollama', or 'openai_compatible'."
        )
    normalized = provider.strip().casefold().replace("-", "").replace("_", "")
    if normalized in ("lmstudio", "lm studio"):
        return "lmstudio"
    if normalized == "ollama":
        return "ollama"
    if normalized in ("openaicompatible", "openai"):
        return "openai_compatible"
    raise ValueError("Unknown LLM provider: {!r}.".format(provider))


def load_model(provider, base_url, model_id, **kwargs):
    provider = _canonical_provider(provider)
    if provider == "lmstudio":
        return load_lmstudio_model(base_url, model_id, **kwargs)
    if provider == "ollama":
        return load_ollama_model(base_url, model_id, **kwargs)
    raise ValueError("OpenAI-Compatible providers do not support model loading.")


def unload_model(provider, base_url, model_id, **kwargs):
    provider = _canonical_provider(provider)
    if provider == "lmstudio":
        return unload_lmstudio_model(base_url, model_id, **kwargs)
    if provider == "ollama":
        return unload_ollama_model(base_url, model_id, **kwargs)
    raise ValueError("OpenAI-Compatible providers do not support model unloading.")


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
    if provider == "openai_compatible":
        return generate_openai_compatible(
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
    custom_base_url="",
    api_key="",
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
    if custom_base_url:
        try:
            models = list_openai_compatible_models(
                custom_base_url,
                api_key=api_key,
                timeout=timeout,
            )
        except Exception as exc:
            statuses.append(
                ProviderStatus(
                    provider="openai_compatible",
                    base_url=custom_base_url,
                    reachable=False,
                    models=[],
                    error=str(exc) or exc.__class__.__name__,
                )
            )
        else:
            statuses.append(
                ProviderStatus(
                    provider="openai_compatible",
                    base_url=custom_base_url,
                    reachable=True,
                    models=models,
                )
            )
    return statuses
