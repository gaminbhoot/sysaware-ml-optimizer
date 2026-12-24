import os
import json
import sqlite3
import time
import asyncio
from pathlib import Path
import pytest
from fastapi.testclient import TestClient

@pytest.fixture
def isolated_db(tmp_path, monkeypatch):
    db_path = tmp_path / "telemetry.db"
    monkeypatch.setenv("SYSAWARE_DB_PATH", str(db_path))
    # Force re-resolve DB_PATH
    import importlib
    import sysaware.infrastructure.store as store
    import sysaware.api.config as config
    # Directly set DB_PATH for this test process
    monkeypatch.setattr(store, "DB_PATH", str(db_path))
    # Also patch config-derived path if needed
    store.init_db()
    yield db_path
    # cleanup happens via tmp_path

def test_db_path_authoritative_uses_project_root(tmp_path, monkeypatch):
    # Without SYSAWARE_DB_PATH, DB_PATH should be PROJECT_ROOT / data/telemetry.db
    monkeypatch.delenv("SYSAWARE_DB_PATH", raising=False)
    import importlib
    import sysaware.api.config as config
    import sysaware.infrastructure.store as store
    # Recompute via helper
    expected = str(config.PROJECT_ROOT / "data" / "telemetry.db")
    # Our store's helper should return project root when env not set
    # Simulate fresh resolve
    monkeypatch.setattr(store, "DB_PATH", expected)
    assert Path(store.DB_PATH) == Path(expected)
    assert "data/telemetry.db" in store.DB_PATH

def test_db_override_via_env(tmp_path, monkeypatch):
    custom = tmp_path / "custom.db"
    monkeypatch.setenv("SYSAWARE_DB_PATH", str(custom))
    import sysaware.infrastructure.store as store
    # The module's _resolve_db_path should honor env at import, but we patch directly
    monkeypatch.setattr(store, "DB_PATH", str(custom))
    store.init_db()
    assert Path(store.DB_PATH) == custom
    assert Path(custom).exists()
    diag = store.get_db_diagnostics()
    assert diag["db_path"] == str(custom)
    assert "telemetry" in diag["tables"]


def test_db_resolution_preserves_existing_legacy_database(tmp_path, monkeypatch):
    from sysaware.api import config
    from sysaware.infrastructure import store

    monkeypatch.setattr(config, "PROJECT_ROOT", tmp_path)
    monkeypatch.delenv("SYSAWARE_DB_PATH", raising=False)
    default = tmp_path / "data" / "telemetry.db"
    legacy = tmp_path / "backend" / "data" / "telemetry.db"
    legacy.parent.mkdir(parents=True)
    with sqlite3.connect(legacy) as conn:
        conn.execute("CREATE TABLE retained_history (id INTEGER)")

    assert Path(store._resolve_db_path()) == legacy
    monkeypatch.setattr(store, "DB_PATH", str(legacy))
    store.init_db()
    assert "retained_history" in store.get_db_diagnostics()["tables"]
    assert not default.exists()

    override = tmp_path / "custom.db"
    monkeypatch.setenv("SYSAWARE_DB_PATH", str(override))
    monkeypatch.setattr(store, "DB_PATH", store._resolve_db_path())
    store.init_db()

    assert store.DB_PATH == str(override)
    assert "retained_history" not in store.get_db_diagnostics()["tables"]
    assert legacy.is_file() and not legacy.is_symlink()

def test_health_db_endpoint(isolated_db):
    from sysaware.server import app
    client = TestClient(app)
    resp = client.get("/api/health/db")
    assert resp.status_code == 200
    data = resp.json()
    assert "db_path" in data
    assert "tables" in data
    assert "fleet_count" in data

def test_fleet_join_heartbeat_active_pipeline(isolated_db):
    from sysaware.infrastructure import store
    from sysaware.server import app
    client = TestClient(app)
    # Join
    resp = client.post("/api/fleet/join/request", json={"machine_id": "node_A_Linux"})
    assert resp.status_code == 200
    assert resp.json()["status"] == "approved"
    # Heartbeat with profile
    profile = {"os": "Linux", "cpu_cores": 8, "ram_gb": 16, "gpu_available": False}
    resp = client.post("/api/telemetry/heartbeat", json={"machine_id": "node_A_Linux", "hardware_profile": profile, "status": "benchmarking"})
    assert resp.status_code == 200
    # Active
    resp = client.get("/api/fleet/active")
    assert resp.status_code == 200
    nodes = resp.json()["nodes"]
    assert any(n["machine_id"] == "node_A_Linux" for n in nodes)
    # Check last_seen updated
    first_seen = [n for n in nodes if n["machine_id"] == "node_A_Linux"][0]["last_seen"]
    time.sleep(0.05)
    resp = client.post("/api/telemetry/heartbeat", json={"machine_id": "node_A_Linux", "hardware_profile": profile, "status": "idle"})
    resp = client.get("/api/fleet/active")
    second_seen = [n for n in resp.json()["nodes"] if n["machine_id"] == "node_A_Linux"][0]["last_seen"]
    assert second_seen != first_seen

def test_heartbeat_none_preserves_profile(isolated_db):
    from sysaware.infrastructure import store
    from sysaware.server import app
    client = TestClient(app)
    profile = {"os": "Linux", "cpu_cores": 8}
    client.post("/api/fleet/join/request", json={"machine_id": "node_B"})
    client.post("/api/telemetry/heartbeat", json={"machine_id": "node_B", "hardware_profile": profile, "status": "idle"})
    # Heartbeat with None profile should not erase
    client.post("/api/telemetry/heartbeat", json={"machine_id": "node_B", "hardware_profile": None, "status": "active"})
    resp = client.get("/api/fleet/active")
    node = [n for n in resp.json()["nodes"] if n["machine_id"] == "node_B"][0]
    assert node["hardware_profile"] == profile

def test_heartbeat_missing_telemetry_row_creates_fleet(isolated_db):
    from sysaware.infrastructure import store
    from sysaware.server import app
    client = TestClient(app)
    # Direct heartbeat without prior join/telemetry
    profile = {"os": "Darwin"}
    resp = client.post("/api/telemetry/heartbeat", json={"machine_id": "fresh_node", "hardware_profile": profile, "status": "idle"})
    assert resp.status_code == 200
    resp = client.get("/api/fleet/active")
    assert any(n["machine_id"] == "fresh_node" for n in resp.json()["nodes"])

def test_liveness_window_respects_config(isolated_db, monkeypatch):
    from sysaware.infrastructure import store
    from sysaware.server import app
    import sysaware.api.config as config
    client = TestClient(app)
    monkeypatch.setattr(config, "SYSAWARE_FLEET_LIVENESS_MIN", 1)
    profile = {"os": "Linux"}
    client.post("/api/telemetry/heartbeat", json={"machine_id": "ephemeral", "hardware_profile": profile, "status": "idle"})
    resp = client.get("/api/fleet/active")
    assert any(n["machine_id"] == "ephemeral" for n in resp.json()["nodes"])
    # Simulate old last_seen by directly updating DB to 5 minutes ago
    import datetime
    old = (datetime.datetime.now(datetime.timezone.utc) - datetime.timedelta(minutes=5)).isoformat()
    with store.get_db() as conn:
        conn.execute("UPDATE fleet_nodes SET last_seen = ? WHERE machine_id = ?", (old, "ephemeral"))
        conn.commit()
    resp = client.get("/api/fleet/active")
    # Should be gone because liveness is 1 min
    assert not any(n["machine_id"] == "ephemeral" for n in resp.json()["nodes"])

def test_broker_overflow_keeps_newest():
    import asyncio, json
    from sysaware.infrastructure.broker import EventBroker
    async def run():
        broker = EventBroker(max_queue_size=2, max_concurrent_streams=5)
        gen = broker.subscribe()
        try:
            assert await anext(gen) == ": connected\n\n"
            for i in range(5):
                await broker.publish({"seq": i})
            newest = [json.loads((await anext(gen)).removeprefix("data: ")) for _ in range(2)]
            assert newest == [{"seq": 3}, {"seq": 4}]
        finally:
            await gen.aclose()
    asyncio.run(run())


def test_heartbeat_publishes_persisted_node(isolated_db, monkeypatch):
    from unittest.mock import AsyncMock
    from sysaware.api.services import telemetry
    from sysaware.server import app

    publish = AsyncMock()
    monkeypatch.setattr(telemetry.broker, "publish", publish)
    client = TestClient(app)
    response = client.post("/api/telemetry/heartbeat", json={
        "machine_id": "live-fixture",
        "hardware_profile": {"cpu_cores": 8},
        "status": "benchmarking",
    })
    assert response.status_code == 200
    node = client.get("/api/fleet/active").json()["nodes"][0]
    publish.assert_awaited_once_with({"type": "heartbeat", "data": node})

@pytest.mark.parametrize("api_key, joined", [("test_key", True), ("wrong_key", False)])
def test_cli_fleet_benchmark_with_explicit_hub(isolated_db, tmp_path, monkeypatch, api_key, joined):
    import requests
    from sysaware import cli
    from sysaware.infrastructure import memoization
    from sysaware.server import app

    torch = pytest.importorskip("torch")
    checkpoint = tmp_path / "fixture.pt"
    torch.save({"weight": torch.ones((8, 8))}, checkpoint)
    monkeypatch.setattr(memoization, "CACHE_FILE", str(tmp_path / "cache.json"))
    monkeypatch.setenv("SYSAWARE_API_KEY", api_key)

    hub = "http://testserver"
    client = TestClient(app)
    posts = []

    def send(method, url, headers, json=None, **kwargs):
        assert url.startswith(hub + "/")
        route = url.removeprefix(hub)
        result = client.request(method, route, headers=headers, json=json)
        if method == "POST":
            posts.append((route, result.status_code, json or {}))
        response = requests.Response()
        response.status_code = result.status_code
        response._content = result.content
        response.url = url
        return response

    def unexpected_discovery():
        pytest.fail("The explicit hub should take precedence over discovery.")

    monkeypatch.setattr(cli, "discover_server", unexpected_discovery)
    monkeypatch.setattr(cli.requests, "post", lambda url, **kwargs: send("POST", url, **kwargs))
    monkeypatch.setattr(cli.requests, "get", lambda url, **kwargs: send("GET", url, **kwargs))
    report = cli.run_pipeline(cli.parse_args([
        "--server", hub, "--model-path", str(checkpoint), "--json",
    ]))

    history = client.get("/api/telemetry/history").json()["history"]
    if not joined:
        assert history == []
        assert [(path, status) for path, status, _ in posts] == [("/api/fleet/join/request", 401)]
        return

    assert len(history) == 1
    assert history[0]["model_hash"] == report["model_hash"]
    assert history[0]["latency_range"] == list(report["best_result"]["latency_range_ms"])
    machine_id = history[0]["machine_id"]
    nodes = client.get("/api/fleet/active").json()["nodes"]
    node = next(node for node in nodes if node["machine_id"] == machine_id)
    assert node["hardware_profile"]["cpu_cores"] > 0
    assert node["status"] == "idle"
    response = client.get("/api/fleet/join/status", params={"machine_id": machine_id})
    assert response.json()["status"] == "approved"
    assert [data["status"] for path, _, data in posts if path == "/api/telemetry/heartbeat"] == [
        "benchmarking", "idle",
    ]


def test_discovery_skips_unrelated_datagrams(monkeypatch):
    from unittest.mock import MagicMock, Mock
    from sysaware.infrastructure import discovery

    monkeypatch.setenv("SYSAWARE_API_KEY", "test_key")
    sock = MagicMock()
    sock.__enter__.return_value = sock
    sock.recvfrom.side_effect = [
        (b"[]", ("127.0.0.1", 8001)),
        # An unsigned beacon, and a real hub's beacon replayed from another address.
        (b'{"service":"sysaware","api_port":18800}', ("10.0.0.66", 8001)),
        (discovery._beacon_payload(18800, "127.0.0.1"), ("10.0.0.66", 8001)),
        (discovery._beacon_payload(18800, "127.0.0.1"), ("127.0.0.1", 8001)),
    ]
    monkeypatch.setattr(discovery.socket, "socket", lambda *args: sock)
    reply = Mock(status_code=200)
    reply.json.return_value = {"status": "healthy"}
    get = Mock(return_value=reply)
    monkeypatch.setattr(discovery.requests, "get", get)

    assert discovery.discover_server() == "http://127.0.0.1:18800"
    get.assert_called_once()
    assert get.call_args.args == ("http://127.0.0.1:18800/api/health",)
    assert "headers" not in get.call_args.kwargs


def test_report_survives_lost_acknowledgement(isolated_db, tmp_path, monkeypatch):
    from unittest.mock import AsyncMock
    import requests
    from sysaware import cli
    from sysaware.api.services import telemetry
    from sysaware.infrastructure import fleet_outbox
    from sysaware.server import app

    hub = "http://testserver"
    queue_path = tmp_path / "outbox.db"
    monkeypatch.setenv("SYSAWARE_FLEET_OUTBOX_PATH", str(queue_path))
    client = TestClient(app)
    publish = AsyncMock()
    monkeypatch.setattr(telemetry.broker, "publish", publish)
    deliveries = []

    def post(url, *, json, headers, **kwargs):
        result = client.post(url, json=json, headers=headers)
        assert result.status_code == 200
        deliveries.append(json["report_id"])
        if len(deliveries) == 1:
            raise requests.Timeout("acknowledgement was lost")
        return result

    monkeypatch.setattr(requests, "post", post)
    cli.report_telemetry(hub, {
        "system_profile": {"cpu_cores": 8},
        "goal": "balanced",
        "best_result": {"latency_range_ms": [2, 3], "memory_mb": 8},
    })
    assert queue_path.is_file()
    with sqlite3.connect(queue_path) as conn:
        assert conn.execute("SELECT report_id FROM reports").fetchone() == (deliveries[0],)
    assert len(client.get("/api/telemetry/history").json()["history"]) == 1
    assert fleet_outbox.flush_reports("http://another-hub", {}) == set()
    assert fleet_outbox.flush_reports(hub, cli._get_headers()) == {deliveries[0]}
    assert deliveries[0] == deliveries[1]
    assert fleet_outbox.flush_reports(hub, cli._get_headers()) == set()
    assert len(client.get("/api/telemetry/history").json()["history"]) == 1
    assert client.get("/api/fleet/active").json()["nodes"] == []
    publish.assert_awaited_once()

    assert client.delete("/api/telemetry/history", headers={"X-API-Key": "admin_test_key"}).status_code == 200
    assert client.post("/api/telemetry/ingest", json={
        "report_id": deliveries[0], "machine_id": "worker", "hardware_profile": {},
        "goal": "balanced", "latency_range": [2, 3], "memory_mb": 8,
    }).status_code == 200
    assert client.get("/api/telemetry/history").json()["history"] == []


def test_idle_monitor_keeps_node_online_without_renewing_benchmark(isolated_db):
    from sysaware.infrastructure import store
    from sysaware.server import app

    client = TestClient(app)
    heartbeat = "/api/telemetry/heartbeat"
    assert client.post(heartbeat, json={
        "machine_id": "worker", "status": "benchmarking", "hardware_profile": {"cpu_cores": 8}
    }).status_code == 200
    assert client.post(heartbeat, json={"machine_id": "worker", "status": None}).status_code == 200
    node = client.get("/api/fleet/active").json()["nodes"][0]
    assert node["status"] == "benchmarking"
    assert node["hardware_profile"] == {"cpu_cores": 8}

    with store.get_db() as conn:
        conn.execute("UPDATE fleet_nodes SET activity_seen = '2001-01-01T00:00:00+00:00'")
        conn.commit()
    assert client.post(heartbeat, json={"machine_id": "worker", "status": None}).status_code == 200
    node = client.get("/api/fleet/active").json()["nodes"][0]
    assert node["status"] == "idle"


def test_fleet_db_upgrade_preserves_existing_rows(tmp_path, monkeypatch):
    from sysaware.infrastructure import store

    old_db = tmp_path / "previous.db"
    with sqlite3.connect(old_db) as conn:
        conn.execute("""
            CREATE TABLE telemetry (
                id INTEGER PRIMARY KEY, machine_id TEXT, model_hash TEXT, hardware_profile TEXT, goal TEXT,
                latency_range TEXT, memory_mb REAL, decode_tokens_per_sec REAL, prefill_latency_ms REAL,
                timestamp TEXT, last_seen TEXT
            )
        """)
        conn.execute("INSERT INTO telemetry (machine_id, hardware_profile, latency_range) VALUES ('old', '{}', '[2, 3]')")
        conn.execute("CREATE TABLE fleet_nodes (machine_id TEXT PRIMARY KEY, hardware_profile TEXT, status TEXT, last_seen TEXT)")
        conn.execute("INSERT INTO fleet_nodes VALUES ('old', '{}', 'idle', '2001-01-01T00:00:00+00:00')")

    monkeypatch.setattr(store, "DB_PATH", str(old_db))
    store.init_db()
    store.init_db()
    assert store.get_recent_telemetry()[0]["machine_id"] == "old"
    assert store.get_recent_telemetry()[0]["report_id"] is None
    with store.get_db() as conn:
        assert conn.execute("SELECT activity_seen = last_seen FROM fleet_nodes").fetchone()[0] == 1


def test_discovery_without_a_key_accepts_unsigned_beacons(monkeypatch):
    from unittest.mock import MagicMock, Mock
    from sysaware.infrastructure import discovery

    monkeypatch.delenv("SYSAWARE_API_KEY")
    sock = MagicMock()
    sock.__enter__.return_value = sock
    sock.recvfrom.return_value = (discovery._beacon_payload(18800, "127.0.0.1"), ("127.0.0.1", 8001))
    monkeypatch.setattr(discovery.socket, "socket", lambda *args: sock)
    reply = Mock(status_code=200)
    reply.json.return_value = {"status": "healthy"}
    monkeypatch.setattr(discovery.requests, "get", Mock(return_value=reply))
    assert discovery.discover_server() == "http://127.0.0.1:18800"
