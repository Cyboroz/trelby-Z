import io
import json
import urllib.error

import pytest

import trelby.ai_providers as ai_providers


def json_response(data):
    return io.BytesIO(json.dumps(data).encode("utf-8"))


def http_error(request, code=404, body=b"not found"):
    return urllib.error.HTTPError(
        request.full_url,
        code,
        "request failed",
        None,
        io.BytesIO(body),
    )


def test_list_lmstudio_models_parses_api_v1_response(monkeypatch):
    requests = []

    def urlopen(request, timeout):
        requests.append((request, timeout))
        return json_response(
            {
                "models": [
                    {
                        "key": "publisher/model-a",
                        "display_name": "Model A",
                        "state": "loaded",
                        "loaded_instances": [{"id": "instance-a"}],
                        "size_bytes": 2048,
                    },
                    {
                        "id": "publisher/model-b",
                        "loaded_instances": [],
                    },
                ]
            }
        )

    monkeypatch.setattr(ai_providers.urllib.request, "urlopen", urlopen)

    models = ai_providers.list_lmstudio_models(timeout=1.5)

    assert models == [
        ai_providers.ModelInfo(
            id="publisher/model-a",
            provider="lmstudio",
            loaded=True,
            size_bytes=2048,
            details="Model A",
            instance_id="instance-a",
        ),
        ai_providers.ModelInfo(id="publisher/model-b", provider="lmstudio"),
    ]
    assert requests[0][0].full_url == "http://127.0.0.1:1234/api/v1/models"
    assert requests[0][1] == 1.5


def test_list_lmstudio_models_falls_back_to_openai_models(monkeypatch):
    requests = []

    def urlopen(request, timeout):
        requests.append(request.full_url)
        assert timeout == ai_providers.DISCOVERY_TIMEOUT
        if request.full_url.endswith("/api/v1/models"):
            raise http_error(request)
        return json_response(
            {
                "data": [
                    {"id": "loaded/model", "owned_by": "local"},
                    {"id": "second/model"},
                ]
            }
        )

    monkeypatch.setattr(ai_providers.urllib.request, "urlopen", urlopen)

    models = ai_providers.list_lmstudio_models("http://localhost:1234/")

    assert requests == [
        "http://localhost:1234/api/v1/models",
        "http://localhost:1234/v1/models",
    ]
    assert [model.id for model in models] == ["loaded/model", "second/model"]
    assert all(model.loaded for model in models)


def test_list_ollama_models_merges_tags_and_loaded_models(monkeypatch):
    def urlopen(request, timeout):
        assert timeout == ai_providers.DISCOVERY_TIMEOUT
        if request.full_url.endswith("/api/tags"):
            return json_response(
                {
                    "models": [
                        {
                            "name": "llama3:latest",
                            "size": 5000,
                            "details": {
                                "family": "llama",
                                "parameter_size": "8B",
                            },
                        },
                        {"model": "qwen2:7b", "size": 7000},
                    ]
                }
            )
        return json_response(
            {"models": [{"name": "llama3:latest", "size": 4500}]}
        )

    monkeypatch.setattr(ai_providers.urllib.request, "urlopen", urlopen)

    models = ai_providers.list_ollama_models("http://localhost:11434")

    assert models == [
        ai_providers.ModelInfo(
            id="llama3:latest",
            provider="ollama",
            loaded=True,
            size_bytes=5000,
            details='{"family": "llama", "parameter_size": "8B"}',
        ),
        ai_providers.ModelInfo(
            id="qwen2:7b",
            provider="ollama",
            size_bytes=7000,
        ),
    ]


def test_unified_load_and_unload_dispatch_to_both_providers(monkeypatch):
    requests = []

    def urlopen(request, timeout):
        requests.append(
            (
                request.full_url,
                request.get_method(),
                json.loads(request.data.decode("utf-8")),
                timeout,
            )
        )
        return json_response({"status": "ok"})

    monkeypatch.setattr(ai_providers.urllib.request, "urlopen", urlopen)

    ai_providers.load_model(
        "lmstudio",
        "http://lmstudio",
        "model-a",
        context_length=4096,
        timeout=30,
    )
    ai_providers.unload_model(
        "lmstudio",
        "http://lmstudio",
        "model-a",
        instance_id="instance-a",
    )
    ai_providers.load_model(
        "ollama",
        "http://ollama",
        "model-b",
        keep_alive="20m",
    )
    ai_providers.unload_model("ollama", "http://ollama", "model-b")

    assert requests == [
        (
            "http://lmstudio/api/v1/models/load",
            "POST",
            {"model": "model-a", "context_length": 4096},
            30,
        ),
        (
            "http://lmstudio/api/v1/models/unload",
            "POST",
            {"instance_id": "instance-a"},
            ai_providers.REQUEST_TIMEOUT,
        ),
        (
            "http://ollama/api/generate",
            "POST",
            {
                "model": "model-b",
                "prompt": "",
                "keep_alive": "20m",
                "stream": False,
            },
            ai_providers.REQUEST_TIMEOUT,
        ),
        (
            "http://ollama/api/generate",
            "POST",
            {
                "model": "model-b",
                "prompt": "",
                "keep_alive": 0,
                "stream": False,
            },
            ai_providers.REQUEST_TIMEOUT,
        ),
    ]


def test_unload_lmstudio_model_discovers_loaded_instance_id(monkeypatch):
    requests = []

    def urlopen(request, timeout):
        requests.append(
            (
                request.full_url,
                json.loads(request.data.decode("utf-8")) if request.data else None,
                timeout,
            )
        )
        if request.full_url.endswith("/api/v1/models"):
            return json_response(
                {
                    "models": [
                        {
                            "id": "model-a",
                            "loaded_instances": [{"id": "instance-a"}],
                        }
                    ]
                }
            )
        return json_response({"status": "ok"})

    monkeypatch.setattr(ai_providers.urllib.request, "urlopen", urlopen)

    ai_providers.unload_lmstudio_model("http://lmstudio", "model-a")

    assert requests == [
        (
            "http://lmstudio/api/v1/models",
            None,
            ai_providers.DISCOVERY_TIMEOUT,
        ),
        (
            "http://lmstudio/api/v1/models/unload",
            {"instance_id": "instance-a"},
            ai_providers.REQUEST_TIMEOUT,
        ),
    ]


def test_generate_text_dispatches_chat_requests_to_both_providers(monkeypatch):
    requests = []

    def urlopen(request, timeout):
        requests.append(
            (
                request.full_url,
                json.loads(request.data.decode("utf-8")),
                timeout,
            )
        )
        if request.full_url.endswith("/v1/chat/completions"):
            return json_response(
                {"choices": [{"message": {"content": "LM Studio answer"}}]}
            )
        return json_response({"message": {"content": "Ollama answer"}})

    monkeypatch.setattr(ai_providers.urllib.request, "urlopen", urlopen)

    assert (
        ai_providers.generate_text(
            "lmstudio",
            "http://lmstudio",
            "model-a",
            "Be concise.",
            "Rewrite this.",
            temperature=0.2,
            max_tokens=120,
            timeout=45,
        )
        == "LM Studio answer"
    )
    assert (
        ai_providers.generate_text(
            "ollama",
            "http://ollama",
            "model-b",
            "Be clear.",
            "Summarize this.",
            temperature=0.4,
            num_ctx=2048,
        )
        == "Ollama answer"
    )

    assert requests[0] == (
        "http://lmstudio/v1/chat/completions",
        {
            "model": "model-a",
            "messages": [
                {"role": "system", "content": "Be concise."},
                {"role": "user", "content": "Rewrite this."},
            ],
            "temperature": 0.2,
            "max_tokens": 120,
        },
        45,
    )
    assert requests[1] == (
        "http://ollama/api/chat",
        {
            "model": "model-b",
            "messages": [
                {"role": "system", "content": "Be clear."},
                {"role": "user", "content": "Summarize this."},
            ],
            "stream": False,
            "options": {"temperature": 0.4, "num_ctx": 2048},
        },
        ai_providers.REQUEST_TIMEOUT,
    )


def test_discover_providers_reports_unreachable_servers(monkeypatch):
    def urlopen(request, timeout):
        assert timeout == 0.5
        raise urllib.error.URLError("{} connection refused".format(request.full_url))

    monkeypatch.setattr(ai_providers.urllib.request, "urlopen", urlopen)

    statuses = ai_providers.discover_providers(timeout=0.5)

    assert [status.provider for status in statuses] == ["lmstudio", "ollama"]
    assert all(not status.reachable for status in statuses)
    assert all(status.models == [] and status.error for status in statuses)


def test_discover_providers_keeps_reachable_provider_when_other_is_down(
    monkeypatch,
):
    def urlopen(request, timeout):
        assert 0 < timeout <= ai_providers.DISCOVERY_TIMEOUT
        if request.full_url.endswith("/api/v1/models"):
            return json_response({"models": [{"id": "local/model"}]})
        raise urllib.error.URLError("connection refused")

    monkeypatch.setattr(ai_providers.urllib.request, "urlopen", urlopen)

    statuses = ai_providers.discover_providers()

    assert statuses[0].reachable is True
    assert [model.id for model in statuses[0].models] == ["local/model"]
    assert statuses[1].reachable is False
    assert statuses[1].error


def test_provider_errors_are_explicit(monkeypatch):
    with pytest.raises(ValueError, match="Unknown LLM provider"):
        ai_providers.load_model("unknown", "http://localhost", "model")

    def urlopen(request, timeout):
        assert timeout == ai_providers.REQUEST_TIMEOUT
        raise urllib.error.URLError("{} offline".format(request.full_url))

    monkeypatch.setattr(ai_providers.urllib.request, "urlopen", urlopen)
    with pytest.raises(RuntimeError, match="failed"):
        ai_providers.generate_text(
            "ollama",
            "http://localhost:11434",
            "model",
            "",
            "Prompt",
        )

    def http_failure(request, timeout):
        assert timeout == ai_providers.REQUEST_TIMEOUT
        raise http_error(request, code=503, body=b"service unavailable")

    monkeypatch.setattr(ai_providers.urllib.request, "urlopen", http_failure)
    with pytest.raises(RuntimeError, match="HTTP 503"):
        ai_providers.load_model("ollama", "http://localhost:11434", "model")
