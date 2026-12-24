import asyncio
import socket
import ssl
import stat

import httpx
import pytest
import uvicorn

from sysaware import server
from sysaware.infrastructure import tls


def free_port():
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        return sock.getsockname()[1]


def test_certificate_is_private_reused_and_replaced_before_it_expires(tmp_path, monkeypatch):
    cert, key = tls.ensure_certificate(tmp_path / "tls", "192.168.1.38")
    assert stat.S_IMODE((tmp_path / "tls" / "192.168.1.38.key").stat().st_mode) == 0o600
    first = open(cert).read()
    assert tls.ensure_certificate(tmp_path / "tls", "192.168.1.38") == (cert, key)
    assert open(cert).read() == first

    real_run = tls.subprocess.run
    monkeypatch.setattr(tls.subprocess, "run", lambda args, **kw: real_run(["false"] if "-checkend" in args else args, **kw))
    tls.ensure_certificate(tmp_path / "tls", "192.168.1.38")
    assert open(cert).read() != first


def test_missing_openssl_is_explained(tmp_path, monkeypatch):
    monkeypatch.setenv("PATH", str(tmp_path))
    with pytest.raises(RuntimeError, match="needs the openssl program"):
        tls.ensure_certificate(tmp_path / "tls", "127.0.0.1")


def test_http_and_https_share_one_app_and_stop_together(tmp_path):
    cert, key = tls.ensure_certificate(tmp_path, "127.0.0.1")
    starts = []

    async def app(scope, receive, send):
        if scope["type"] == "lifespan":
            starts.append((await receive())["type"])
            await send({"type": "lifespan.startup.complete"})
            await receive()
            return await send({"type": "lifespan.shutdown.complete"})
        await send({"type": "http.response.start", "status": 200, "headers": []})
        await send({"type": "http.response.body", "body": f"{scope['scheme']} {id(asyncio.get_running_loop())}".encode()})

    async def run():
        http_port, https_port = free_port(), free_port()
        servers = []
        original = uvicorn.Server.__init__

        def remember(self, config):
            original(self, config)
            servers.append(self)

        with pytest.MonkeyPatch.context() as patch:
            patch.setattr(uvicorn.Server, "__init__", remember)
            task = asyncio.create_task(server.serve(
                uvicorn.Config(app, port=http_port, log_level="error"),
                uvicorn.Config(app, port=https_port, log_level="error", lifespan="off", ssl_certfile=cert, ssl_keyfile=key),
            ))
            while len(servers) < 2 or not all(item.started for item in servers):
                await asyncio.sleep(0.02)
        # Trusting only this certificate also proves that it is valid for the address.
        async with httpx.AsyncClient(verify=ssl.create_default_context(cafile=cert), trust_env=False) as client:
            plain = (await client.get(f"http://127.0.0.1:{http_port}")).text.split()
            secure = (await client.get(f"https://127.0.0.1:{https_port}")).text.split()
        servers[0].should_exit = True
        await task
        return plain, secure

    plain, secure = asyncio.run(asyncio.wait_for(run(), 15))
    assert (plain[0], secure[0]) == ("http", "https")
    assert plain[1] == secure[1]
    assert starts == ["lifespan.startup"]
