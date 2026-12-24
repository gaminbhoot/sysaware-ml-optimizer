import os
import pytest
from fastapi.testclient import TestClient
from sysaware.server import app

@pytest.fixture
def auth_client(monkeypatch):
    # Enable API key authentication by setting environment variables
    monkeypatch.setenv("SYSAWARE_API_KEY", "test_secret_key")
    monkeypatch.setenv("SYSAWARE_DISABLE_AUTH", "false")
    # Re-initialize the key variable in the server module
    import sysaware.server as server
    import sysaware.api.config as config
    monkeypatch.setattr(server, "SYSAWARE_API_KEY", "test_secret_key")
    monkeypatch.setattr(config, "SYSAWARE_API_KEY", "test_secret_key")
    monkeypatch.setattr(config, "SYSAWARE_DISABLE_AUTH", False)
    
    client = TestClient(app)
    return client

def test_api_key_auth_enforced_when_configured(auth_client):
    # Request without key should fail with 401
    response = auth_client.get("/api/fleet/active")
    assert response.status_code == 401
    assert "Unauthorized" in response.json()["detail"]

    # Request with invalid key should fail with 401
    response = auth_client.get("/api/fleet/active", headers={"X-API-Key": "wrong_key"})
    assert response.status_code == 401

    # Request with valid key should succeed
    response = auth_client.get("/api/fleet/active", headers={"X-API-Key": "test_secret_key"})
    assert response.status_code == 200

    # Request with Bearer Token should succeed
    response = auth_client.get("/api/fleet/active", headers={"Authorization": "Bearer test_secret_key"})
    assert response.status_code == 200

    # /api/system is now auth-protected and should require key
    response = auth_client.get("/api/system")
    assert response.status_code == 401

    response = auth_client.get("/api/system", headers={"X-API-Key": "test_secret_key"})
    assert response.status_code == 200

def test_admin_endpoints_require_admin_key(auth_client, monkeypatch):
    monkeypatch.setenv("SYSAWARE_ADMIN_KEY", "admin_secret_key")
    import sysaware.server as server
    import sysaware.api.config as config
    monkeypatch.setattr(server, "SYSAWARE_ADMIN_KEY", "admin_secret_key")
    monkeypatch.setattr(config, "SYSAWARE_ADMIN_KEY", "admin_secret_key")

    response = auth_client.get("/api/telemetry/history", headers={"X-API-Key": "test_secret_key"})
    assert response.status_code == 200
    # Enforce separate admin key
    
    # Try calling admin endpoint with regular api key: should get 403 Forbidden
    response = auth_client.delete("/api/telemetry/history", headers={"X-API-Key": "test_secret_key"})
    assert response.status_code == 403
    assert "Forbidden" in response.json()["detail"]

    # Try with admin key: should succeed (since db clear is mockable/runnable)
    response = auth_client.delete("/api/telemetry/history", headers={"X-API-Key": "admin_secret_key"})
    assert response.status_code == 200

    response = auth_client.delete(
        "/api/telemetry/history?range_type=invalid",
        headers={"X-API-Key": "admin_secret_key"},
    )
    assert response.status_code == 422

def test_model_path_confinement():
    client = TestClient(app)
    # Outside path should be rejected
    payload = {
        "model_path": "/etc/passwd",
        "unsafe_load": False
    }
    response = client.post("/api/model/analyze", json=payload)
    assert response.status_code == 400
    assert "Model path is outside" in response.json()["detail"]

def test_proxy_host_allowlist():
    client = TestClient(app)
    # Target outside allowed loopback / proxies
    payload = {
        "host": "evil-website.com",
        "port": 1234
    }
    response = client.post("/api/lmstudio/sync", json=payload)
    assert response.status_code == 400
    assert "proxy allowlist" in response.json()["detail"]

def test_self_approval_prevention():
    client = TestClient(app)
    payload = {
        "machine_id": "test_node_id"
    }
    # If X-Machine-ID matches the node being approved, reject.
    # Note: approve is an admin route, so we must provide the admin API key.
    response = client.post(
        "/api/fleet/join/approve",
        json=payload,
        headers={"X-API-Key": "admin_test_key", "X-Machine-ID": "test_node_id"}
    )
    assert response.status_code == 400
    assert "Nodes cannot approve their own" in response.json()["detail"]

def test_production_error_masking(monkeypatch):
    import sysaware.server as server
    import sysaware.api.config as config
    monkeypatch.setattr(server, "IS_PRODUCTION", True)
    monkeypatch.setattr(config, "IS_PRODUCTION", True)
    
    # Analyze with non-existent allowed file should return a generic message in production
    payload = {
        "model_path": "artifacts/nonexistent_model.pt",
        "unsafe_load": False
    }
    client = TestClient(app)
    response = client.post("/api/model/analyze", json=payload)
    assert response.status_code == 400
    assert response.json()["detail"] == "Failed to load or analyze model"

def test_auth_enforced_by_default_in_dev_mode(monkeypatch):
    # Simulate dev mode with no API key set
    import sysaware.server as server
    import sysaware.api.config as config
    monkeypatch.setattr(server, "ENV", "development")
    monkeypatch.setattr(config, "ENV", "development")
    monkeypatch.setattr(config, "SYSAWARE_DISABLE_AUTH", False)
    monkeypatch.setattr(config, "IS_DEV", True)
    monkeypatch.setattr(server, "IS_DEV", True)
    monkeypatch.setattr(config, "SYSAWARE_BIND", "0.0.0.0")
    monkeypatch.setattr(server, "SYSAWARE_BIND", "0.0.0.0")
    
    # We patch SYSAWARE_API_KEY to simulate what happens at startup when unset
    import secrets
    generated_key = "sysaware_" + secrets.token_hex(16)
    monkeypatch.setattr(server, "SYSAWARE_API_KEY", generated_key)
    monkeypatch.setattr(config, "SYSAWARE_API_KEY", generated_key)
    
    client = TestClient(app)
    response = client.get("/api/fleet/active")
    assert response.status_code == 401
    
    response = client.get("/api/fleet/active", headers={"X-API-Key": generated_key})
    assert response.status_code == 200

def test_limit_upload_size_middleware_chunked():
    client = TestClient(app)
    
    # Define a generator that yields chunks
    def chunk_generator():
        # Yield 3 MB of data, which exceeds default 2 MB limit
        for _ in range(3):
            yield b"a" * (1024 * 1024)
            
    response = client.post("/api/fleet/join/request", content=chunk_generator())
    assert response.status_code == 413
    assert "payload too large" in response.json()["detail"].lower()

def test_telemetry_stream_token_auth(monkeypatch):
    # Set a fixed API key
    monkeypatch.setenv("SYSAWARE_API_KEY", "my_test_key")
    monkeypatch.setenv("SYSAWARE_DISABLE_AUTH", "false")
    import sysaware.server as server
    import sysaware.api.config as config
    monkeypatch.setattr(server, "SYSAWARE_API_KEY", "my_test_key")
    monkeypatch.setattr(config, "SYSAWARE_API_KEY", "my_test_key")
    monkeypatch.setattr(config, "SYSAWARE_DISABLE_AUTH", False)
    
    # Mock broker.subscribe to prevent infinite block during test stream reading
    async def mock_subscribe():
        yield "data: {}\n\n"
    monkeypatch.setattr(server.broker, "subscribe", mock_subscribe)
    
    client = TestClient(app)
    client.no_auth_inject = True
    
    # 1. Request stream-token using API key
    response = client.post("/api/auth/stream-token", headers={"X-API-Key": "my_test_key"})
    assert response.status_code == 200
    token = response.json()["token"]
    assert token.startswith("stream_")
    
    # 2. Try streaming with the token - should succeed (status 200)
    with client.stream("GET", f"/api/telemetry/stream?token={token}") as stream_res:
        assert stream_res.status_code == 200
        
    # 3. Try using the same token again - should fail with 401 (since it is one-time use)
    with client.stream("GET", f"/api/telemetry/stream?token={token}") as stream_res2:
        assert stream_res2.status_code == 401

def test_chat_stream_timeout(monkeypatch):
    import sysaware.server as server
    import time
    
    class MockClient:
        def chat_stream(self, messages, model_id):
            while True:
                yield {"choices": [{"delta": {"content": "hello"}}]}
                
    from sysaware.core.lmstudio import LMStudioClient
    monkeypatch.setattr(LMStudioClient, "chat_stream", MockClient.chat_stream)
    
    # Monkeypatch CHAT_STREAM_TIMEOUT to be near zero to trigger asyncio.timeout immediately
    import sysaware.api.config as config
    monkeypatch.setattr(server, "CHAT_STREAM_TIMEOUT", 0.001)
    monkeypatch.setattr(config, "CHAT_STREAM_TIMEOUT", 0.001)
    
    client = TestClient(app)
    payload = {
        "messages": [{"role": "user", "content": "hello"}],
        "host": "127.0.0.1",
        "port": 1234,
        "stream": True
    }
    
    with client.stream("POST", "/api/chat/stream", json=payload) as response:
        assert response.status_code == 200
        events = []
        for line in response.iter_lines():
            if line:
                decoded_line = line if isinstance(line, str) else line.decode('utf-8')
                events.append(decoded_line)
        
        assert any("timed out" in e for e in events)


def test_dev_no_auth_loopback(monkeypatch):
    import sysaware.server as server
    import sysaware.api.config as config
    monkeypatch.setattr(server, "IS_DEV", True)
    monkeypatch.setattr(config, "IS_DEV", True)
    monkeypatch.setattr(server, "SYSAWARE_BIND", "127.0.0.1")
    monkeypatch.setattr(config, "SYSAWARE_BIND", "127.0.0.1")
    monkeypatch.setattr(server, "SYSAWARE_API_KEY", "test_key")
    monkeypatch.setattr(config, "SYSAWARE_API_KEY", "test_key")
    
    client = TestClient(app, base_url="http://localhost:8000")
    client.no_auth_inject = True
    # Auth should be bypassed, so we expect 200 OK
    response = client.get("/api/fleet/active")
    assert response.status_code == 200

    # A DNS name rebound to loopback does not get the bypass.
    response = client.get("/api/fleet/active", headers={"Host": "evil.example:8000"})
    assert response.status_code == 401


def test_dev_auth_non_loopback(monkeypatch):
    import sysaware.server as server
    import sysaware.api.config as config
    monkeypatch.setattr(config, "SYSAWARE_DISABLE_AUTH", False)
    monkeypatch.setattr(server, "IS_DEV", True)
    monkeypatch.setattr(config, "IS_DEV", True)
    monkeypatch.setattr(server, "SYSAWARE_BIND", "0.0.0.0")
    monkeypatch.setattr(config, "SYSAWARE_BIND", "0.0.0.0")
    monkeypatch.setattr(server, "SYSAWARE_API_KEY", "test_key")
    monkeypatch.setattr(config, "SYSAWARE_API_KEY", "test_key")
    
    client = TestClient(app)
    client.no_auth_inject = True
    # Bound to non-loopback, so auth must be enforced -> 401 Unauthorized
    response = client.get("/api/fleet/active")
    assert response.status_code == 401
    
    # Request with correct key should pass
    # Note: conftest.py's auto-injection is disabled, so we explicitly provide it
    response = client.get("/api/fleet/active", headers={"X-API-Key": "test_key"})
    assert response.status_code == 200


def test_env_loader_parsing():
    lines = [
        "ENV=development",
        "export SYSAWARE_API_KEY=my_cool_dev_key",
        "SYSAWARE_ADMIN_KEY='my_cool_admin_key'",
        "# comment line",
        "   ",
        "EXPORTED_VAR = \"with quotes\""
    ]
    
    parsed = {}
    for line in lines:
        line = line.strip()
        if line and not line.startswith("#"):
            if line.startswith("export "):
                line = line[7:].strip()
            if "=" in line:
                key, val = line.split("=", 1)
                val = val.strip()
                if (val.startswith('"') and val.endswith('"')) or (val.startswith("'") and val.endswith("'")):
                    val = val[1:-1]
                parsed[key.strip()] = val
                
    assert parsed["ENV"] == "development"
    assert parsed["SYSAWARE_API_KEY"] == "my_cool_dev_key"
    assert parsed["SYSAWARE_ADMIN_KEY"] == "my_cool_admin_key"
    assert parsed["EXPORTED_VAR"] == "with quotes"

def test_cors_covers_preflight_and_auth_errors():
    client = TestClient(app)
    client.no_auth_inject = True
    origin = {"Origin": "http://localhost:5173"}
    preflight = client.options("/api/system", headers={
        **origin, "Access-Control-Request-Method": "GET", "Access-Control-Request-Headers": "x-api-key",
    })
    assert preflight.status_code == 200
    assert preflight.headers["access-control-allow-origin"] == origin["Origin"]

    denied = client.get("/api/system", headers=origin)
    assert denied.status_code == 401
    assert denied.headers["access-control-allow-origin"] == origin["Origin"]


def test_fleet_client_key_can_use_the_backend_blacklist():
    client = TestClient(app)
    entry = {"machine_id": "blacklist-node", "backend": "int8", "reason": "crash"}
    assert client.post("/api/telemetry/blacklist", json=entry).status_code == 200
    saved = client.get("/api/telemetry/blacklist").json()["blacklist"]
    assert any(row["machine_id"] == "blacklist-node" and row["backend"] == "int8" for row in saved)


def test_proxy_allowlist_ignores_case(monkeypatch):
    import runpy
    from sysaware.api import config

    monkeypatch.setenv("SYSAWARE_ALLOWED_PROXIES", "MyHost.local")
    assert runpy.run_path(config.__file__)["ALLOWED_PROXIES"] == ["myhost.local"]


@pytest.mark.parametrize("client_ip, headers, is_dev, status", [
    ("127.0.0.1", {}, True, 200),
    ("127.0.0.1", {"Sec-Fetch-Site": "same-origin"}, True, 200),
    ("192.168.1.20", {}, True, 401),
    ("192.168.1.20", {"Host": "localhost:8000"}, True, 401),
    ("127.0.0.1", {"Host": "192.168.1.5:8000"}, True, 401),
    ("127.0.0.1", {"Host": "evil.example"}, True, 401),
    ("127.0.0.1", {"X-Forwarded-For": "203.0.113.9"}, True, 401),
    ("127.0.0.1", {"Sec-Fetch-Site": "cross-site"}, True, 401),
    ("127.0.0.1", {}, False, 401),
])
def test_open_server_trusts_only_direct_local_requests(monkeypatch, client_ip, headers, is_dev, status):
    import sysaware.api.config as config
    monkeypatch.setattr(config, "SYSAWARE_BIND", "0.0.0.0")
    monkeypatch.setattr(config, "SYSAWARE_API_KEY", "test_key")
    monkeypatch.setattr(config, "SYSAWARE_DISABLE_AUTH", False)
    monkeypatch.setattr(config, "IS_DEV", is_dev)
    client = TestClient(app, base_url="http://localhost:8000", client=(client_ip, 50000))
    assert client.get("/api/fleet/active", headers={"X-API-Key": "", **headers}).status_code == status
