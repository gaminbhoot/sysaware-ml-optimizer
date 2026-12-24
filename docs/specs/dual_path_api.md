# Spec: Dual-Path Diagnostic & Tuning API

This spec defines the requirements for the new dual-path API endpoints in the SysAware ML Optimizer backend.

The diagnostic currently checks for float32 weights. The runtime benchmark measures generation speed and time to first token with one request, two requests at once, and a long prompt, using the currently loaded runtime configuration. Context and layer-split tuning remain planned.

## 1. Path A: Custom Model Diagnostic Engine
**Endpoint:** `POST /api/diagnose/custom/stream`
**Purpose:** Analyze raw model weights (e.g., `.pt`, `.safetensors`) for architectural and data-type inefficiencies.

### Acceptance Criteria (AC)
1. **AC-A1:** Accepts `model_path` (string) and `unsafe_load` (boolean).
2. **AC-A2:** Returns a `StreamingResponse` (SSE).
3. **AC-A3:** Yields progress updates with `status: "analyzing"`.
4. **AC-A4:** Yields specific diagnostic findings:
    - `dtype_inefficiency`: Detection of high-precision types where low-precision would suffice.
    - `dead_neurons`: Detection of layers with near-zero activations/weights.
    - `quantization_headroom`: Estimate of how much precision can be lost without accuracy drop.
5. **AC-A5:** Handles file not found or load errors by yielding `status: "error"`.

## 2. Path B: Runtime Tuner
**Endpoint:** `POST /api/tune/runtime/stream`
**Purpose:** Benchmarking and optimizing runtime parameters for pre-built models (LM Studio, Ollama).

### Runtime benchmark contract

- Accepts `model_id`, `source` (`lmstudio`, `lms`, or `ollama`), and optional `host` and `port`.
- Streams progress and completes with `mode: "benchmark"` and a sample for each test. `tokens_per_second` and `time_to_first_token_seconds` are per-request averages of the values the runtime reports. `combined_tokens_per_second` is all output tokens divided by wall-clock time.
- Sends one unmeasured warm-up request first, so model loading is not counted. Every prompt is unique, so prompt caching does not affect results.

## 3. Inference Estimator
**Endpoint:** `POST /api/estimate/inference`
**Purpose:** Predict tok/s using trained regression models.

### Acceptance Criteria (AC)
1. **AC-C1:** Accepts `hardware_specs` (dict) and `model_metadata` (dict).
2. **AC-C2:** Returns a JSON object with `predicted_tok_s` and `confidence_interval`.
3. **AC-C3:** Uses the Two-Regressor architecture (In-VRAM vs. RAM-Spill).
