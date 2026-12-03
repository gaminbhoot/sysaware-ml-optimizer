from concurrent.futures import ThreadPoolExecutor
from time import perf_counter
from typing import Any, Callable, Generator
from sysaware.infrastructure.clients import RuntimeConnectionError


def runtime_benchmark_generator(model_id: str, complete: Callable[[], int]) -> Generator[dict[str, Any], None, None]:
    """Measure aggregate throughput at one and two requests on the current runtime."""
    samples = []
    yield {"status": "starting", "mode": "benchmark", "message": f"Benchmarking {model_id} with the current runtime settings."}
    for concurrency in (1, 2):
        yield {"status": "tuning", "message": f"Testing concurrency {concurrency}."}
        start = perf_counter()
        try:
            with ThreadPoolExecutor(max_workers=concurrency) as executor:
                requests_in_flight = [executor.submit(complete) for _ in range(concurrency)]
                output_tokens = sum(request.result() for request in requests_in_flight)
        except RuntimeConnectionError as exc:
            yield {"status": "error", "code": "runtime_unavailable", "detail": str(exc)}
            return
        elapsed = perf_counter() - start
        samples.append({
            "concurrency": concurrency,
            "output_tokens": output_tokens,
            "elapsed_seconds": elapsed,
            "tokens_per_second": output_tokens / elapsed,
        })
        yield {"status": "progress", "message": f"Generated {output_tokens} tokens in {elapsed:.2f} seconds."}
    yield {"status": "complete", "mode": "benchmark", "samples": samples}

def runtime_tune_generator(model_id: str, source: str, system_profile: dict) -> Generator[dict[str, Any], None, None]:
    """Return illustrative settings for a simulated runtime tuning session."""
    # shortcut: simulated inputs and output, replace with runtime measurements when benchmarking is implemented
    yield {"status": "starting", "mode": "simulation", "message": f"Simulating settings for {model_id} ({source})."}
    
    # 1. Context Length
    yield {"status": "tuning", "step": "context_length", "message": "Choosing an example context length from the VRAM profile."}
    vram_gb = system_profile.get("gpu_vram_gb", 8.0)
    max_ctx = 32768 if vram_gb >= 24 else 8192
    yield {"status": "progress", "step": "context_length", "result": max_ctx, "message": f"Example context length: {max_ctx} tokens."}
    
    # 2. Layer Split
    yield {"status": "tuning", "step": "layer_split", "message": "Preparing an example GPU/CPU split."}
    yield {"status": "progress", "step": "layer_split", "result": {"gpu_layers": "all", "cpu_layers": 0}, "message": "Example split: 100% GPU."}
    
    # 3. Concurrency
    yield {"status": "tuning", "step": "concurrency", "message": "Preparing sample throughput across concurrent streams."}
    concurrency_data = [
        {"streams": 1, "tok_s": 45.2},
        {"streams": 2, "tok_s": 42.1},
        {"streams": 4, "tok_s": 35.8}
    ]
    yield {"status": "progress", "step": "concurrency", "result": concurrency_data, "message": "Sample throughput is lowest at 4 streams."}
    
    yield {
        "status": "complete",
        "mode": "simulation",
        "optimal_config": {
            "num_ctx": max_ctx,
            "num_gpu": -1, # All
            "concurrency_limit": 3
        }
    }
