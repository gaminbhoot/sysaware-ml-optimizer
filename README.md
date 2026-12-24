# SysAware ML Optimizer

> A distributed, hardware-aware ecosystem designed to dynamically profile, diagnose, and accelerate LLMs based on physical hardware capabilities across CPU, GPU, Apple Silicon (MPS), and NPUs.

SysAware ML Optimizer has evolved from a single-machine profiling engine into a **comprehensive, dual-path diagnostic and runtime tuning suite**. By bridging the gap between raw weights and runtime backends, it provides actionable architectural insights and precise performance estimations for both custom and pre-built models.

---

## ⚡ The Dual-Path Architecture

SysAware now orchestrates two distinct optimization journeys:

### 🛠️ Path A: Model Diagnostic (Custom Models)
The dtype scan flags float32 parameters in raw checkpoints (`.pt`, `.safetensors`) so you can evaluate whether lower-precision weights are appropriate.

### ⚙️ Path B: Runtime Benchmark
Sync a loaded LM Studio or Ollama model in Model Hub. The Tuner measures aggregate output tokens per second for one request and two concurrent requests at the runtime's current settings.

---

## ✨ Key Features

- **🧠 Inference Estimator**: Predict tokens-per-second (tok/s) before loading a model. Powered by a **RandomForest Regressor** trained on community benchmarks and lab-measured ground truth, specifically optimized for Apple Silicon and RAM-spill conditions.
- **💬 Prompt Engine Laboratory**: A dual-purpose workspace to restructure prompts for token-efficiency in the **Prompt Lab**, and immediately test them in a **Live Chat** interface connected to your backend LLM.
- **🛰️ Distributed Telemetry**: Unified **Fleet Dashboard** to monitor multiple inference nodes across a LAN using UDP autodiscovery and SSE (Server-Sent Events).
- **🎨 Cinematic Model Hub**: A premium, stateful UI for model orchestration, featuring live progress tracking for long-running diagnostic and tuning sessions.
- **🛡️ Secure Ingest**: Enforces strict security boundaries with verified safetensors support and optional unsafe-load flags for legacy checkpoints.

---

## 📁 Project Structure

```text
sysaware-ml-optimizer/
├── backend/                # Backend code
│   └── sysaware/           # Core backend package
│       ├── core/           # Diagnostic, Tuning, and ML modules
│       │   ├── diagnostic.py # Path A logic
│       │   ├── tuner.py      # Path B logic
│       │   ├── estimator.py  # tok/s prediction engine
│       │   └── lmstudio.py   # Live bridge/proxy
│       ├── server.py       # Central API & Telemetry hub
│       └── cli.py          # CLI entry point
├── frontend/               # Vite + React (TypeScript) dashboard
├── data/                   # ML models, benchmark CSVs, and SQLite DB
├── scripts/                # Data augmentation and training pipelines
├── docs/                   # Architectural plans and evolution roadmap
├── tests/                  # Comprehensive Pytest & Playwright E2E suite
└── venv/                   # Local Python environment
```

---

## 🚀 Quickstart

Use **Python 3.11+** and **Node.js 20.19+ on the 20.x line or 22.12+**.

### 1. Initialize the Backend
The server handles diagnostics, proxied chat, and telemetry.

```bash
# From the root directory
python3 -m venv venv
source venv/bin/activate
pip install -r requirements.txt

# Start the Hub (Default: http://localhost:8000)
export PYTHONPATH=$PYTHONPATH:.
python backend/sysaware/server.py
```

### 2. Launch the Model Hub
Monitor and tune your models via the cinematic dashboard.

```bash
cd frontend
npm install
npm run dev
```

### 3. Running Fleet Telemetry (LAN)

SysAware Fleet works over your Local Area Network (LAN). The CLI discovers the server via UDP `:8001` when possible, but UDP broadcast is not reliable on all networks (VPN, AP isolation, firewall). The **reliable path is explicit `--server`**.

#### Server (hub) — run once on the machine that will host the dashboard

```bash
# Set separate client and admin keys before starting the LAN hub
SYSAWARE_BIND=0.0.0.0 SYSAWARE_DISABLE_AUTH=false python backend/sysaware/server.py
# Logs: DB ready: path=.../data/telemetry.db  and  Discovery beacon: 192.168.1.10 -> 192.168.1.255:8001
```

* Fleet uses `data/telemetry.db` by default. If that file is missing or empty, an existing non-empty `backend/data/telemetry.db` stays in use. Set `SYSAWARE_DB_PATH` to select a specific database.
* Diagnostics: `GET http://<SERVER-LAN-IP>:8000/api/health/db` → `{db_path, tables, fleet_count}`.
* Liveness: nodes stay active for `SYSAWARE_FLEET_LIVENESS_MIN` minutes (default `5`, heartbeat every `30s`).

#### Client — run on each LAN machine

```bash
# Use the hub's LAN address and the path to your local checkpoint
python backend/sysaware/cli.py --server "http://192.168.1.10:8000" --model-path "/path/to/model.safetensors" --goal latency

# Use UDP discovery when the client and hub can receive each other's broadcasts
python backend/sysaware/cli.py --model-path "/path/to/model.safetensors" --goal latency
# Logs: Discovery found http://192.168.1.10:8000 via UDP  vs  No Fleet server discovered via UDP
```

If discovery finds a server but `401 API key mismatch` is logged, set `SYSAWARE_API_KEY` on the client to match the server.

The CLI sends heartbeats while a benchmark runs. To keep an idle client visible in Live and retry queued reports, leave this command running on that client:

```bash
python backend/sysaware/cli.py --fleet-monitor --server "http://192.168.1.10:8000"
```

Completed reports are saved locally before upload. If the hub is unavailable, the monitor or the next benchmark pointed at the same hub sends them later. The local queue defaults to `backend/data/fleet-outbox.db`. Set `SYSAWARE_FLEET_OUTBOX_PATH` to use another writable location. Use a stable hub address so subsequent runs can find its queue.

Nodes age out of Live when their heartbeats stop. See [Fleet reliability](docs/FLEET_RELIABILITY.md) for the design and verification cases.

#### Browser — open the Fleet dashboard

* **LAN:** `http://<SERVER-LAN-IP>:8000/fleet` — FastAPI serves the built frontend (`frontend/dist`) on the same origin as the API. This is the supported LAN URL.
* **Phones and other devices:** on the Settings page, select **Add a device** and scan the QR code. The device stays connected without the API key until you remove it there.
* **HTTPS:** start the hub with `SYSAWARE_HTTPS=true` to also serve `https://<SERVER-LAN-IP>:8443`, which **Add a device** then uses. Phones need it for the microphone. The hub makes its own certificate with `openssl` and keeps it in `data/tls`, so each browser shows a warning the first time. Port 8000 stays open over plain HTTP for Fleet clients.
* A browser on the computer running the server needs no key in development mode, even when the server is open to the network. Any program on that computer can then use the API, including admin actions. Set `ENV=production` to always require a key, for example behind a reverse proxy.
* Enter the API key on the Settings page when the server requires authentication. A regular key can read Fleet history. Removing nodes or clearing history requires the admin key.
* **Local dev:** `http://localhost:5173` (Vite proxies `/api` to the hub on port 8000). The dev server only accepts connections from this machine. Run the benchmark client with the hub's LAN address if the client is on another machine.

#### CORS

Default dev (`SYSAWARE_DISABLE_AUTH=true`) allows `*` via `CORS_ALLOW_ORIGIN_REGEX` so LAN browsers work without config. For restricted deployments set:

```bash
SYSAWARE_CORS_ORIGINS=http://192.168.1.10:8000,http://192.168.1.10:5173,http://localhost:5173
```

#### Troubleshooting LAN

* If `GET /api/fleet/active` returns `500 no such table`, check the startup log or `/api/health/db` for the database path and restart the server to initialize the schema.
* `Discovery: Could not bind to UDP 8001` → firewall/VPN blocks broadcast — use `--server` explicitly.
* `Fleet API Degraded` banner in UI → backend `500`, last known fleet retained (check `GET /api/health/db`).

#### Firewall

Allow `TCP 8000` and `UDP 8001` on the server host.


### 4. Training the Estimator (Optional)
To update the inference predictor with the latest benchmarks:

```bash
# Scrape latest data and train the RandomForest models
python scripts/augment_benchmarks_v2.py
python scripts/train_estimator_v2.py
```

---

## 🧪 Testing & Validation

SysAware enforces high code quality through a dual-layered test suite:

*   **Backend (Pytest)**: `pytest tests/test_dual_path_api.py`
*   **Frontend (Playwright)**: `npx playwright test`

## Runtime notes

- Model Hub's **Browse** opens the server's configured model directories in the browser. Set `SYSAWARE_ALLOWED_MODEL_DIRS` to provide model locations.
- Voice input sends PCM WAV from the browser. The API also accepts WebM when FFmpeg is installed on the server.
- CLI `--export-deploy` packages a scriptable PyTorch module as `deploy/model.ts` with an authenticated inference runner. A weights-only checkpoint needs its model architecture before it can serve predictions. Set `SYSAWARE_API_KEY` to start the exported runner. The systemd template reads its key from `/etc/sysaware-model.env`.
- Docker Compose requires API and admin keys and publishes on localhost by default. Set `SYSAWARE_PUBLISH_HOST` to a LAN address when remote clients should connect.

## 📜 License
Distributed under the MIT License.
