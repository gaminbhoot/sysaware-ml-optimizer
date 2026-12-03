import pytest
import asyncio
import json
import threading
from unittest.mock import Mock, patch, MagicMock
from fastapi.testclient import TestClient
import sys
sys.path.insert(0, 'backend')
from sysaware.server import app

@pytest.fixture
def client():
    return TestClient(app)


def test_chat_reads_runtime_stream_off_the_event_loop(monkeypatch):
    from sysaware.api import helpers
    from sysaware.api.services import runtimes

    async def collect():
        loop_thread = threading.get_ident()
        reading_threads = []

        def runtime_stream(*args):
            reading_threads.append(threading.get_ident())
            yield {"content": "Hello"}

        monkeypatch.setattr(helpers, "chat_worker", runtime_stream)
        events = [event async for event in runtimes.chat_stream("127.0.0.1", 1234, [], "model", 5)]

        assert events == [{"content": "Hello"}]
        assert len(reading_threads) == 1
        assert reading_threads[0] != loop_thread

    asyncio.run(collect())


def test_lmstudio_chat_stream_mock(client):
    """Mock LM Studio streaming and verify SysAware forwards it"""
    # Mock requests.post to simulate LM Studio streaming
    mock_resp = Mock(status_code=200)

    def mock_post(url, json=None, stream=False, timeout=None, **kwargs):
        # Simulate streaming lines
        lines = [
            b'data: {"id":"chatcmpl-1","object":"chat.completion.chunk","choices":[{"delta":{"content":"Hello"},"index":0}]}',
            b'data: {"id":"chatcmpl-1","object":"chat.completion.chunk","choices":[{"delta":{"content":"!"},"index":0}]}',
            b'data: [DONE]',
        ]
        mock_resp.iter_lines.return_value = iter(lines)
        return mock_resp

    with patch('sysaware.infrastructure.clients.lmstudio.requests.post', side_effect=mock_post):
        payload = {
            "messages": [{"role": "user", "content": "hello"}],
            "model_id": "qwen2.5-0.5b-instruct-mlx",
            "host": "127.0.0.1",
            "port": 1234,
            "stream": True
        }
        with client.stream("POST", "/api/chat/stream", json=payload) as resp:
            assert resp.status_code == 200
            contents = []
            for line in resp.iter_lines():
                if line:
                    decoded = line.decode() if isinstance(line, bytes) else line
                    if decoded.startswith("data: "):
                        data = json.loads(decoded[6:])
                        if "content" in data:
                            contents.append(data["content"])
            assert "".join(contents) == "Hello!"
            assert data == {"status": "done"}
    mock_resp.close.assert_called_once()

def test_lmstudio_chat_with_reasoning_mock(client):
    """Qwen3 reasoning_content should be wrapped in <think> and forwarded"""
    def mock_post(url, json=None, stream=False, timeout=None, **kwargs):
        mock_resp = Mock()
        mock_resp.status_code = 200
        lines = [
            b'data: {"choices":[{"delta":{"reasoning_content":"thinking about hello"},"index":0}]}',
            b'data: {"choices":[{"delta":{"content":"Hello!"},"index":0}]}',
            b'data: [DONE]',
        ]
        mock_resp.iter_lines.return_value = iter(lines)
        return mock_resp

    with patch('sysaware.infrastructure.clients.lmstudio.requests.post', side_effect=mock_post):
        payload = {
            "messages": [{"role":"user","content":"hello"}],
            "model_id": "qwen3-0.6b-mlx",
            "host": "127.0.0.1",
            "port": 1234
        }
        with client.stream("POST", "/api/chat/stream", json=payload) as resp:
            assert resp.status_code == 200
            full = ""
            for line in resp.iter_lines():
                if line:
                    decoded = line.decode() if isinstance(line, bytes) else line
                    if decoded.startswith("data: "):
                        try:
                            data = json.loads(decoded[6:])
                            if "content" in data:
                                full += data["content"]
                        except:
                            pass
            # Should contain <think> wrappers
            assert "<think>" in full
            assert "Hello!" in full

def test_lmstudio_list_models_mock(client):
    """Mock GET /v1/models and verify listing"""
    def mock_get(url, timeout=None, **kwargs):
        mock_resp = Mock()
        mock_resp.status_code = 200
        if "api/v1/models" in url:
            mock_resp.json.return_value = {
                "models": [
                    {"key":"qwen2.5-0.5b-instruct-mlx","display_name":"Qwen2.5 0.5B Instruct","params_string":"0.5B","size_bytes":293989098,"loaded":True,"loaded_instances":[{"id":"qwen2.5-0.5b-instruct-mlx"}]},
                    {"key":"qwen3-0.6b-mlx","display_name":"Qwen3 0.6B","params_string":"0.6B","size_bytes":351383582,"loaded":True,"loaded_instances":[]},
                ]
            }
        else:
            mock_resp.json.return_value = {"data": []}
        return mock_resp

    with patch('sysaware.infrastructure.clients.lmstudio.requests.get', side_effect=mock_get):
        resp = client.get("/api/lmstudio/models?host=127.0.0.1&port=1234")
        assert resp.status_code == 200
        data = resp.json()
        assert data["status"] == "success"
        assert len(data["models"]) >= 2
        # Check smallest model is present
        ids = [m["model_id"] for m in data["models"]]
        assert "qwen2.5-0.5b-instruct-mlx" in ids

def test_chat_model_selection_smallest(client):
    """When no model_id, backend should auto-select smallest"""
    # Mock _get_models_from_api to return unsorted list with Gemma first
    def mock_get_models(self):
        return [
            {"key":"gemma-4-12b-it-mlx","display_name":"Gemma 4 12B Instruct","params_string":"12B","size_bytes":12748554014,"type":"llm","loaded":False,"loaded_instances":[]},
            {"key":"qwen2.5-0.5b-instruct-mlx","display_name":"Qwen2.5 0.5B Instruct","params_string":"0.5B","size_bytes":293989098,"type":"llm","loaded":True,"loaded_instances":[{"id":"qwen2.5-0.5b-instruct-mlx"}]},
            {"key":"qwen3-0.6b-mlx","display_name":"Qwen3 0.6B","params_string":"0.6B","size_bytes":351383582,"type":"llm","loaded":True,"loaded_instances":[]},
        ]

    def mock_post(url, json=None, stream=False, timeout=None, **kwargs):
        # Capture model used
        assert json["model"] == "qwen2.5-0.5b-instruct-mlx", f"Expected smallest model, got {json['model']}"
        mock_resp = Mock()
        mock_resp.status_code = 200
        mock_resp.iter_lines.return_value = iter([b'data: {"choices":[{"delta":{"content":"hi"},"index":0}]}', b'data: [DONE]'])
        return mock_resp

    with patch('sysaware.infrastructure.clients.lmstudio.LMStudioClient._get_models_from_api', mock_get_models):
        with patch('sysaware.infrastructure.clients.lmstudio.requests.post', side_effect=mock_post):
            payload = {
                "messages": [{"role":"user","content":"hello"}],
                "model_id": None,
                "host": "127.0.0.1",
                "port": 1234
            }
            with client.stream("POST", "/api/chat/stream", json=payload) as resp:
                assert resp.status_code == 200
                # Should succeed with auto-selected smallest

def test_chat_error_handling(client):
    """LM Studio error should be forwarded as error event"""
    def mock_post(url, json=None, stream=False, timeout=None, **kwargs):
        mock_resp = Mock()
        mock_resp.status_code = 500
        mock_resp.text = "internal error"
        return mock_resp

    with patch('sysaware.infrastructure.clients.lmstudio.requests.post', side_effect=mock_post):
        payload = {
            "messages": [{"role":"user","content":"hello"}],
            "model_id": "qwen2.5-0.5b-instruct-mlx",
            "host": "127.0.0.1",
            "port": 1234
        }
        with client.stream("POST", "/api/chat/stream", json=payload) as resp:
            assert resp.status_code == 200
            found_error = False
            for line in resp.iter_lines():
                if line:
                    decoded = line.decode() if isinstance(line, bytes) else line
                    if "error" in decoded.lower():
                        found_error = True
            assert found_error
