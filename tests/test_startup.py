import importlib.util
import runpy
import shutil
import subprocess
import sys
from pathlib import Path

import pytest
from fastapi.testclient import TestClient


def test_environment_takes_precedence_over_dotenv(tmp_path, monkeypatch):
    from sysaware.api import config

    config_path = tmp_path / "config.py"
    shutil.copyfile(Path(config.__file__), config_path)
    (tmp_path / "pyproject.toml").touch()
    (tmp_path / ".env").write_text(
        "SYSAWARE_BIND=0.0.0.0\nSYSAWARE_DISABLE_AUTH=true\n"
        "SYSAWARE_CORS_ORIGINS=http://localhost:5173\n",
        encoding="utf-8",
    )
    monkeypatch.setenv("SYSAWARE_BIND", "127.0.0.1")
    monkeypatch.setenv("SYSAWARE_DISABLE_AUTH", "false")
    monkeypatch.setenv("SYSAWARE_CORS_ORIGINS", "")
    monkeypatch.delenv("SYSAWARE_CORS_ORIGINS")

    settings = runpy.run_path(str(config_path))
    assert settings["SYSAWARE_BIND"] == "127.0.0.1"
    assert settings["SYSAWARE_DISABLE_AUTH"] is False
    assert settings["CORS_ORIGINS"] == ["http://localhost:5173"]


@pytest.fixture
def built_frontend_client(tmp_path, monkeypatch):
    from sysaware.api import config

    dist = tmp_path / "frontend" / "dist"
    dist.mkdir(parents=True)
    (dist / "index.html").write_text("<main>SysAware app</main>", encoding="utf-8")
    (dist / "favicon.svg").write_text("<svg/>", encoding="utf-8")
    monkeypatch.setattr(config, "PROJECT_ROOT", tmp_path)
    spec = importlib.util.spec_from_file_location(
        "sysaware.api._test_app", Path(config.__file__).with_name("app.py")
    )
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return TestClient(module.app)


def test_built_frontend_serves_deep_links_and_preserves_404s(built_frontend_client):
    headers = {"Accept": "text/html"}
    assert built_frontend_client.get("/model", headers=headers).text == "<main>SysAware app</main>"
    assert built_frontend_client.get("/favicon.svg").text == "<svg/>"
    assert built_frontend_client.get("/assets/missing.js", headers=headers).status_code == 404
    assert built_frontend_client.get("/api/missing", headers=headers).status_code == 404
    assert built_frontend_client.get("/api/health").status_code == 200


def test_workers_can_reload_a_directly_started_server():
    """Spawned workers rerun the server file under the name __mp_main__."""
    server = Path(__file__).resolve().parents[1] / "backend" / "sysaware" / "server.py"
    code = f"import runpy; runpy.run_path({str(server)!r}, run_name='__mp_main__')"
    result = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True)
    assert result.returncode == 0, result.stderr
