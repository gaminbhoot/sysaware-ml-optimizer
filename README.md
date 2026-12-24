# SysAware ML Optimizer

**Run AI models on your own computer, see how fast they really are, and use them from your phone.**

[![CI](https://github.com/gaminbhoot/sysaware-ml-optimizer/actions/workflows/ci.yml/badge.svg)](https://github.com/gaminbhoot/sysaware-ml-optimizer/actions/workflows/ci.yml)
[![License: MIT](https://img.shields.io/badge/License-MIT-green.svg)](LICENSE)

![System Profiler on a Mac, listing its cores, memory, graphics and Neural Engine](docs/screenshots/mac-profiler.webp)

## What it does

Apps such as LM Studio and Ollama let people run AI models privately, without a cloud service. They leave three questions open: what can my computer handle, how fast is this model here, and how do I use it from my other devices?

SysAware answers them in one dashboard:

- **Profile:** detects the processor, memory, graphics and AI hardware of the computer.
- **Benchmark:** measures the real speed of the loaded model.
- **Chat:** streams replies from the model to any connected device, with voice input.
- **Connect:** adds a phone by scanning a QR code, with no password to type.
- **Monitor:** shows benchmark results from several computers in one place.

## On a phone

The model runs on the computer. The phone connects over Wi-Fi. These screenshots are from a real Android phone.

| Chat by voice with a model running on a Mac | Scan the phone's own hardware |
| :---: | :---: |
| <img src="docs/screenshots/android-chat.webp" width="300" alt="Chat on an Android phone: the model has replied and spoken words are appearing in the message box"> | <img src="docs/screenshots/android-scan.webp" width="300" alt="Device scan on an Android phone showing Adreno 810 graphics and 8 CPU threads"> |

## Measured results

Qwen3 0.6B in LM Studio on an Apple M5 Pro with 24 GB of memory. Each value is the median of three runs.

| Test | Speed per request | Wait for the first word |
| :--- | ---: | ---: |
| One request | 377 tokens/s | 0.02 s |
| Two requests at once | 316 tokens/s (591 combined) | 0.03 s |
| Long prompt, about 1,000 tokens | 338 tokens/s | 0.11 s |

This is a very small model. Larger models are slower.

## How it works

```mermaid
flowchart LR
    Phone["Phone or laptop<br/>browser"] -- "HTTPS + device token" --> Hub
    Mac["Browser on<br/>the same computer"] --> Hub
    CLI["Command line tool<br/>on other computers"] -- "benchmark reports" --> Hub
    Hub["SysAware hub<br/>FastAPI"] --> Runtime["LM Studio or Ollama<br/>runs the model"]
    Hub --> DB[("SQLite<br/>history and devices")]
```

| Part | Built with |
| :--- | :--- |
| Dashboard | React 19, TypeScript, Vite, Tailwind CSS |
| Hub | Python, FastAPI, SQLite, server-sent events |
| Machine learning | PyTorch, Transformers, scikit-learn |
| Quality | Pytest, Vitest, GitHub Actions |

## Engineering highlights

- **Measurements that caching cannot inflate.** AI apps reuse work for repeated prompts, so every benchmark request starts with unique text. [Code](backend/sysaware/core/tuner.py)
- **Simple and safe device pairing.** The QR code works once and expires after a few minutes. The hub stores only a hash of each device's token, and access can be removed at any time. [Code](backend/sysaware/api/services/devices.py)
- **Reports survive network failures.** Results are saved locally, sent again later, and counted once even if the hub receives them twice. [Design](docs/FLEET_RELIABILITY.md)
- **Honest hardware data.** Some browsers replace hardware details with made-up values to stop tracking. The device scan detects this in Brave and says so instead of showing them. [Code](frontend/src/lib/deviceScan.ts)
- **HTTPS without a cloud service.** The hub can create its own certificate, so phones can use the microphone and chats are encrypted on the network. [Code](backend/sysaware/infrastructure/tls.py)

## Quick start

You need Python 3.11+, Node.js 22.12+, and [LM Studio](https://lmstudio.ai) or [Ollama](https://ollama.com) with a model loaded and its local server on.

```bash
git clone https://github.com/gaminbhoot/sysaware-ml-optimizer.git
cd sysaware-ml-optimizer

# Build the dashboard
PLAYWRIGHT_SKIP_BROWSER_DOWNLOAD=1 npm ci --prefix frontend
npm run build --prefix frontend

# Start the hub
python3 -m venv venv
source venv/bin/activate
pip install -r requirements.txt
python backend/sysaware/server.py
```

Open **http://localhost:8000**.

**To connect a phone,** stop the hub and start it again with a key of your choice:

```bash
SYSAWARE_BIND=0.0.0.0 SYSAWARE_HTTPS=true SYSAWARE_API_KEY="choose-a-long-random-key" python backend/sysaware/server.py
```

Then select **Settings → Add a device** and scan the QR code. The phone warns once about the certificate, because your computer made it. [Setup and operations](docs/SETUP.md) covers several computers, Docker and all settings.

## Run the tests

```bash
pip install pytest
python -m pytest -q
npm test --prefix frontend
```

GitHub Actions runs both suites on every push and pull request.

## Project layout

```text
backend/sysaware/
├── api/              web API, access checks, device pairing
├── core/             benchmarks, model checks, prompt tools
├── infrastructure/   hardware detection, database, networking
├── server.py         starts the hub
└── cli.py            command line tool
frontend/src/         dashboard
tests/                backend tests
docs/                 setup and design notes
```

## Current limits

- The benchmark measures speed at the current settings. It does not change them for you.
- The speed estimator, used to predict performance before a model is loaded, learned from about 50 benchmark rows. Treat its numbers as rough.
- Voice input uses the browser's own speech service when there is one, which may send audio to the browser's maker. Otherwise Whisper runs on the hub.
- Browsers hide some phone details, such as the exact model and memory above 8 GB on Android.

## License

[MIT](LICENSE)
