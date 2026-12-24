import pytest
from pydantic import ValidationError
from sysaware.api.schemas import (
    AnalyzeRequest,
    PromptRequest,
    ChatRequest,
    BaselineRequest,
)

def test_analyze_request_defaults():
    req = AnalyzeRequest(model_path="/path/to/model")
    assert req.model_path == "/path/to/model"
    assert req.unsafe_load is False

def test_prompt_request_defaults():
    req = PromptRequest(prompt="Hello")
    assert req.prompt == "Hello"
    assert req.intent == "general"

def test_chat_request_defaults():
    req = ChatRequest(messages=[{"role": "user", "content": "hi"}])
    assert req.messages[0].role == "user"
    assert req.model_id is None
    assert req.host == "127.0.0.1"
    assert req.port == 1234
    assert req.stream is True

def test_baseline_request_validation():
    # Invalid - missing system_profile
    with pytest.raises(ValidationError):
        BaselineRequest(model_path="/path/to/model")
