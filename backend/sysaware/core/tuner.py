from concurrent.futures import ThreadPoolExecutor
from time import perf_counter
from typing import Any, Callable, Generator
from uuid import uuid4
from sysaware.infrastructure.clients import RuntimeConnectionError

SHORT_CONTEXT = ""
LONG_CONTEXT = "The quick brown fox jumps over the lazy dog. " * 100  # roughly 1,000 tokens

TESTS = [
    ("single", 1, SHORT_CONTEXT, "Testing one request."),
    ("concurrent", 2, SHORT_CONTEXT, "Testing two requests at once."),
    ("long_prompt", 1, LONG_CONTEXT, "Testing a long prompt."),
]


def _prompt(context: str) -> str:
    # Runtimes cache repeated prompts, so a unique start keeps every request a full measurement.
    return f"Run {uuid4()}. {context}Count from 1 to 200, one number per line."


def runtime_benchmark_generator(model_id: str, complete: Callable[[str], dict]) -> Generator[dict[str, Any], None, None]:
    """Measure generation speed and time to first token with the current runtime settings."""
    samples = []
    yield {"status": "starting", "mode": "benchmark", "message": f"Benchmarking {model_id} with the current runtime settings."}
    try:
        yield {"status": "tuning", "message": "Loading the model and warming up."}
        complete(_prompt(SHORT_CONTEXT))
        for test, concurrency, context, message in TESTS:
            yield {"status": "tuning", "message": message}
            start = perf_counter()
            with ThreadPoolExecutor(max_workers=concurrency) as executor:
                results = list(executor.map(complete, [_prompt(context) for _ in range(concurrency)]))
            elapsed = perf_counter() - start
            output_tokens = sum(result["output_tokens"] for result in results)
            sample = {
                "test": test,
                "concurrency": concurrency,
                "output_tokens": output_tokens,
                "elapsed_seconds": elapsed,
                # Per request, as the runtime reports it.
                "tokens_per_second": sum(result["tokens_per_second"] for result in results) / concurrency,
                "time_to_first_token_seconds": sum(result["time_to_first_token_seconds"] for result in results) / concurrency,
                # A runtime may queue requests, so combined speed has to come from the clock.
                "combined_tokens_per_second": output_tokens / elapsed,
            }
            samples.append(sample)
            yield {"status": "progress", "message": f"{sample['tokens_per_second']:.1f} tok/s per request, first token in {sample['time_to_first_token_seconds']:.2f} s."}
    except RuntimeConnectionError as exc:
        yield {"status": "error", "code": "runtime_unavailable", "detail": str(exc)}
        return
    yield {"status": "complete", "mode": "benchmark", "samples": samples}
