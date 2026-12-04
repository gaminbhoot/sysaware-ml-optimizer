import json
import tempfile
from pathlib import Path
from typing import Any

DOCKERFILE_CPU = """FROM python:3.11-slim

WORKDIR /app

RUN apt-get update && apt-get install -y --no-install-recommends \\
    build-essential \\
    curl \\
    && rm -rf /var/lib/apt/lists/*

# Add non-root user for security compliance
RUN groupadd -g 1000 sysaware && useradd -u 1000 -g sysaware -m -s /bin/bash sysaware

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY . .

# Adjust permissions and run as non-root
RUN chown -R sysaware:sysaware /app
USER sysaware

# Senior ML Engineer Best Practice: Health Check
HEALTHCHECK --interval=30s --timeout=30s --start-period=5s --retries=3 \\
  CMD curl -f http://localhost:8000/health || exit 1

ENTRYPOINT ["uvicorn", "runner:app", "--host", "0.0.0.0", "--port", "8000"]
"""

DOCKERFILE_CUDA = """FROM nvidia/cuda:12.1.0-runtime-ubuntu22.04

WORKDIR /app

RUN apt-get update && apt-get install -y --no-install-recommends \\
    python3-pip \\
    python3-dev \\
    curl \\
    && rm -rf /var/lib/apt/lists/*

# Add non-root user for security compliance
RUN groupadd -g 1000 sysaware && useradd -u 1000 -g sysaware -m -s /bin/bash sysaware

COPY requirements.txt .
RUN pip3 install --no-cache-dir -r requirements.txt

COPY . .

# Adjust permissions and run as non-root
RUN chown -R sysaware:sysaware /app
USER sysaware

# Senior ML Engineer Best Practice: Health Check
HEALTHCHECK --interval=30s --timeout=30s --start-period=5s --retries=3 \\
  CMD curl -f http://localhost:8000/health || exit 1

ENTRYPOINT ["uvicorn", "runner:app", "--host", "0.0.0.0", "--port", "8000"]
"""

RUNNER_TEMPLATE = """from contextlib import asynccontextmanager
from pathlib import Path
import json
import os
import secrets
import time

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import JSONResponse
from pydantic import BaseModel, FiniteFloat, PositiveInt
import torch


CONFIG = json.loads({config_json})
MODEL = None
DEVICE = "cpu"
INPUT_DTYPE = torch.float32


@asynccontextmanager
async def lifespan(app: FastAPI):
    global MODEL, DEVICE, INPUT_DTYPE
    target = CONFIG.get("metadata", {{}}).get("device")
    if target == "cuda" and torch.cuda.is_available():
        DEVICE = "cuda"
    elif target == "mps" and torch.backends.mps.is_available():
        DEVICE = "mps"
    path = os.getenv("MODEL_PATH", str(Path(__file__).with_name("{model_name}")))
    MODEL = torch.jit.load(path, map_location=DEVICE).eval()
    INPUT_DTYPE = next(
        (tensor.dtype for tensor in MODEL.parameters() if tensor.is_floating_point()),
        torch.float32,
    )
    try:
        yield
    finally:
        MODEL = None


app = FastAPI(title="SysAware Optimized Model Server", lifespan=lifespan)


class InferenceRequest(BaseModel):
    data: list[FiniteFloat]
    shape: list[PositiveInt] | None = None


class InferenceResponse(BaseModel):
    prediction: list[float]
    latency_ms: float


ENV = os.getenv("ENV") or os.getenv("SYSAWARE_ENV") or "production"
DISABLE_AUTH = os.getenv("SYSAWARE_DISABLE_AUTH", "false").lower() == "true"
API_KEY = os.getenv("SYSAWARE_API_KEY")
if not API_KEY and not DISABLE_AUTH:
    if ENV.lower() == "production":
        raise RuntimeError("SYSAWARE_API_KEY is required for the deployment runner.")
    API_KEY = "sysaware_runner_" + secrets.token_hex(16)
    print("Development runner API key:", API_KEY)


@app.middleware("http")
async def verify_auth(request: Request, call_next):
    if request.url.path == "/health" or DISABLE_AUTH:
        return await call_next(request)
    provided_key = request.headers.get("X-API-Key")
    if not provided_key:
        provided_key = request.headers.get("Authorization", "").removeprefix("Bearer ")
    if provided_key != API_KEY:
        return JSONResponse(status_code=401, content={{"detail": "Unauthorized: Invalid or missing API key."}})
    return await call_next(request)


@app.get("/health")
def health():
    return {{"status": "healthy", "model_loaded": MODEL is not None}}


@app.post("/predict", response_model=InferenceResponse)
def predict(request: InferenceRequest):
    if MODEL is None:
        raise HTTPException(status_code=503, detail="Model not loaded")

    start = time.perf_counter()
    try:
        with torch.inference_mode():
            inputs = torch.tensor(request.data, dtype=INPUT_DTYPE, device=DEVICE)
            if request.shape:
                inputs = inputs.reshape(request.shape)
            output = MODEL(inputs)
    except (ValueError, RuntimeError) as exc:
        raise HTTPException(status_code=400, detail="Input does not match the exported model.") from exc
    if not isinstance(output, torch.Tensor):
        raise HTTPException(status_code=500, detail="The deployed model must return a tensor.")
    return InferenceResponse(
        prediction=output.flatten().tolist(), latency_ms=(time.perf_counter() - start) * 1000,
    )


if __name__ == "__main__":
    import uvicorn
    uvicorn.run(app, host=os.getenv("SYSAWARE_BIND", "127.0.0.1"), port=8000)
"""

SYSTEMD_TEMPLATE = """[Unit]
Description=SysAware Optimized ML Model Service ({model_name})
After=network.target

[Service]
Type=simple
User=sysaware
WorkingDirectory="{work_dir}"
EnvironmentFile=/etc/sysaware-model.env
Environment="MODEL_PATH={model_path}"
ExecStart=/usr/bin/python3 "{work_dir}/runner.py"
Restart=always

[Install]
WantedBy=multi-user.target
"""

def export_deployment_artifacts(report: dict[str, Any], output_dir: str = "deploy") -> str:
    """Export the tuned PyTorch module and a runnable TorchScript deployment."""
    import torch

    model = report.get("model_obj")
    if not isinstance(model, torch.nn.Module):
        raise ValueError("Deployment export requires a runnable PyTorch module. A weights-only checkpoint has no model architecture to serve.")

    try:
        scripted = torch.jit.script(model.cpu().eval())
    except Exception as exc:
        raise ValueError("The optimized model could not be compiled for TorchScript deployment.") from exc

    config = report["best_config"]
    out_path = Path(output_dir).absolute()
    model_filename = "model.ts"
    runner_content = RUNNER_TEMPLATE.format(
        config_json=repr(json.dumps(config)), model_name=model_filename,
    )
    service = SYSTEMD_TEMPLATE.format(
        model_name=model_filename, work_dir=out_path, model_path=out_path / model_filename,
    )
    dockerfile = DOCKERFILE_CUDA if config.get("metadata", {}).get("device") == "cuda" else DOCKERFILE_CPU

    out_path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=out_path.parent) as staging:
        files = Path(staging)
        scripted.save(str(files / model_filename))
        (files / "runner.py").write_text(runner_content, encoding="utf-8")
        (files / "requirements.txt").write_text("torch\nfastapi\nuvicorn\npydantic\n", encoding="utf-8")
        (files / "Dockerfile").write_text(dockerfile, encoding="utf-8")
        (files / "sysaware-model.service").write_text(service, encoding="utf-8")
        out_path.mkdir(exist_ok=True)
        for artifact in files.iterdir():
            artifact.replace(out_path / artifact.name)
    return str(out_path)
