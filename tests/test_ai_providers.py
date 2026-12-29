import io
import json
import threading
import time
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


def test_generate_text_stream_parses_lmstudio_sse_reasoning_and_content(monkeypatch):
    chunks = [
        {
            "model": "actual-model",
            "choices": [
                {"delta": {"reasoning_content": "Considering the line."}}
            ],
        },
        {
            "model": "actual-model",
            "choices": [{"delta": {"content": "Rewritten line."}}],
        },
    ]
    response = io.BytesIO(
        b"".join(
            ("data: {}\n\n".format(json.dumps(chunk))).encode("utf-8")
            for chunk in chunks
        )
        + b"data: [DONE]\n\n"
    )
    requests = []
    progress = []

    def urlopen(request, timeout):
        requests.append(
            (
                request.full_url,
                json.loads(request.data.decode("utf-8")),
                timeout,
            )
        )
        return response

    monkeypatch.setattr(ai_providers.urllib.request, "urlopen", urlopen)

    result = ai_providers.generate_text_stream(
        "lmstudio",
        "http://lmstudio",
        "selected-model",
        "System",
        "User",
        idle_timeout=8,
        on_progress=progress.append,
    )

    assert result == "Rewritten line."
    assert requests[0][0] == "http://lmstudio/v1/chat/completions"
    assert requests[0][1]["stream"] is True
    assert requests[0][2] == 8
    assert any("Ragionamento in corso" in message for message in progress)
    assert any("Scrittura in corso" in message for message in progress)
    assert any("actual-model" in message for message in progress)


def test_generate_text_stream_stops_when_cancel_event_is_set(monkeypatch):
    class BlockingResponse:
        def __init__(self):
            self.release = threading.Event()

        def __iter__(self):
            yield (
                b'data: {"choices":[{"delta":{"content":"First token"}}]}\n'
            )
            self.release.wait(2)
            yield b"data: [DONE]\n"

        def close(self):
            self.release.set()

    response = BlockingResponse()
    cancel_event = threading.Event()
    monkeypatch.setattr(
        ai_providers.urllib.request,
        "urlopen",
        lambda request, timeout: response,
    )

    def on_progress(message):
        if "Scrittura in corso" in message:
            cancel_event.set()

    with pytest.raises(RuntimeError, match="Generation cancelled"):
        ai_providers.generate_text_stream(
            "lmstudio",
            "http://lmstudio",
            "model-a",
            "System",
            "User",
            idle_timeout=1,
            cancel_event=cancel_event,
            on_progress=on_progress,
        )

    assert response.release.is_set()


def test_generate_text_stream_uses_idle_not_total_timeout(monkeypatch):
    class DelayedResponse:
        def __iter__(self):
            yield b'data: {"choices":[{"delta":{"content":"A"}}]}\n'
            time.sleep(0.03)
            yield b'data: {"choices":[{"delta":{"content":"B"}}]}\n'
            time.sleep(0.03)
            yield b"data: [DONE]\n"

        def close(self):
            pass

    monkeypatch.setattr(
        ai_providers.urllib.request,
        "urlopen",
        lambda request, timeout: DelayedResponse(),
    )

    assert (
        ai_providers.generate_text_stream(
            "lmstudio",
            "http://lmstudio",
            "model-a",
            "System",
            "User",
            idle_timeout=0.05,
        )
        == "AB"
    )


def test_generate_text_supports_output_caps_and_lmstudio_frequency_penalty(
    monkeypatch,
):
    requests = []

    def urlopen(request, timeout):
        requests.append(
            (
                request.full_url,
                json.loads(request.data.decode("utf-8")),
            )
        )
        if request.full_url.endswith("/v1/chat/completions"):
            return json_response(
                {"choices": [{"message": {"content": "LM Studio answer"}}]}
            )
        return json_response({"message": {"content": "Ollama answer"}})

    monkeypatch.setattr(ai_providers.urllib.request, "urlopen", urlopen)

    ai_providers.generate_text(
        "lmstudio",
        "http://lmstudio",
        "model-a",
        "Be concise.",
        "Rewrite this.",
        max_tokens=256,
        frequency_penalty=0.2,
    )
    ai_providers.generate_text(
        "ollama",
        "http://ollama",
        "model-b",
        "Be concise.",
        "Rewrite this.",
        max_tokens=300,
    )

    assert requests[0][1]["max_tokens"] == 256
    assert requests[0][1]["frequency_penalty"] == 0.2
    assert requests[1][1]["options"]["num_predict"] == 300


def test_generate_lmstudio_reports_reasoning_token_exhaustion(monkeypatch):
    def urlopen(request, timeout):
        return json_response(
            {
                "choices": [
                    {
                        "finish_reason": "length",
                        "message": {
                            "content": "",
                            "reasoning_content": "Internal reasoning",
                        },
                    }
                ]
            }
        )

    monkeypatch.setattr(ai_providers.urllib.request, "urlopen", urlopen)

    with pytest.raises(RuntimeError, match="max_tokens during reasoning"):
        ai_providers.generate_lmstudio(
            "http://lmstudio",
            "reasoning-model",
            "Rewrite only the selection.",
            "Selection.",
            max_tokens=1536,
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
