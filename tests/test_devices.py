import pytest
from fastapi.testclient import TestClient

from sysaware.api import config
from sysaware.api.services import devices
from sysaware.infrastructure import discovery, store
from sysaware.server import app

KEY = {"X-API-Key": "test_key"}
ADMIN = {"X-API-Key": "admin_test_key"}
NO_KEY = {"X-API-Key": ""}


@pytest.fixture
def client(monkeypatch):
    monkeypatch.setattr(config, "SYSAWARE_BIND", "0.0.0.0")
    monkeypatch.setattr(config, "SYSAWARE_HTTPS", False)
    monkeypatch.setattr(config, "SYSAWARE_API_KEY", "test_key")
    monkeypatch.setattr(config, "SYSAWARE_ADMIN_KEY", "admin_test_key")
    monkeypatch.setattr(devices, "_pending", None)
    yield TestClient(app)
    for device in store.list_devices():
        store.remove_device(device["id"])


def new_code(client):
    return client.post("/api/devices/code", headers=KEY).json()["url"].split("#")[1]


def claim(client, code, name="iPhone"):
    return client.post("/api/devices/claim", headers=NO_KEY, json={"code": code, "name": name})


def test_device_connects_without_the_key_until_removed(client):
    token = {"X-API-Key": claim(client, new_code(client)).json()["token"]}
    assert client.get("/api/fleet/active", headers=token).status_code == 200

    listed = client.get("/api/devices", headers=KEY).json()["devices"]
    assert [device["name"] for device in listed] == ["iPhone"]
    assert "token" not in str(listed)
    with store.get_db() as conn:
        assert token["X-API-Key"] not in str([tuple(row) for row in conn.execute("SELECT * FROM devices")])

    assert client.delete(f"/api/devices/{listed[0]['id']}", headers=KEY).status_code == 200
    assert client.get("/api/fleet/active", headers=token).status_code == 401


def test_codes_work_once_and_expire(client, monkeypatch):
    code = new_code(client)
    assert claim(client, "wrong").status_code == 400
    assert claim(client, code).status_code == 200
    assert claim(client, code).status_code == 400

    replaced = new_code(client)
    new_code(client)
    assert claim(client, replaced).status_code == 400

    monkeypatch.setattr(devices, "CODE_SECONDS", -1)
    assert claim(client, new_code(client)).status_code == 400
    assert len(store.list_devices()) == 1


def test_devices_cannot_manage_devices_or_use_admin_routes(client):
    token = {"X-API-Key": claim(client, new_code(client)).json()["token"]}
    assert client.get("/api/devices", headers=token).status_code == 403
    assert client.post("/api/devices/code", headers=token).status_code == 403
    assert client.delete("/api/devices/1", headers=token).status_code == 403
    assert client.delete("/api/telemetry/history", headers=token).status_code == 403


def test_managing_devices_needs_a_key(client):
    assert client.post("/api/devices/code", headers=NO_KEY).status_code == 401
    assert client.get("/api/devices", headers=NO_KEY).status_code == 401
    assert client.get("/api/devices", headers=ADMIN).status_code == 200
    assert client.get("/api/devices", headers={"X-API-Key": "sadev_made_up"}).status_code == 401


def test_qr_address_is_reachable_from_the_network(client, monkeypatch):
    monkeypatch.setattr(discovery, "_pick_lan_ipv4", lambda: "192.168.1.5")
    local = TestClient(app, base_url="http://localhost:8000")
    assert local.post("/api/devices/code", headers=KEY).json()["url"].startswith("http://192.168.1.5:8000/pair#")
    named = TestClient(app, base_url="https://hub.example")
    assert named.post("/api/devices/code", headers=KEY).json()["url"].startswith("https://hub.example/pair#")

    monkeypatch.setattr(config, "SYSAWARE_BIND", "127.0.0.1")
    assert local.post("/api/devices/code", headers=KEY).status_code == 409


def test_code_uses_the_secure_address_when_https_is_on(client, monkeypatch):
    monkeypatch.setattr(discovery, "_pick_lan_ipv4", lambda: "192.168.1.38")
    monkeypatch.setattr(config, "SYSAWARE_HTTPS", True)
    local = TestClient(app, base_url="http://localhost:8000")
    assert local.post("/api/devices/code", headers=KEY).json()["url"].startswith("https://192.168.1.38:8443/pair#")
