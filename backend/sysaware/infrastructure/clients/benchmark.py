import requests

from . import RuntimeConnectionError


def measure_completion(model_id: str, runtime: str, host: str, port: int, prompt: str) -> dict[str, float]:
    """Make one bounded request and read the token count and timings the runtime reports."""
    if runtime == "ollama":
        path = "/api/chat"
        payload = {
            "model": model_id,
            "messages": [{"role": "user", "content": prompt}],
            "options": {"num_predict": 128, "temperature": 0},
            "stream": False,
        }
    else:
        path = "/api/v1/chat"
        payload = {
            "model": model_id,
            "input": prompt,
            "max_output_tokens": 128,
            "temperature": 0,
            "store": False,
            "stream": False,
        }

    url_host = f"[{host}]" if ":" in host and not host.startswith("[") else host
    try:
        response = requests.post(f"http://{url_host}:{port}{path}", json=payload, timeout=(5, 120), allow_redirects=False)
        response.raise_for_status()
        data = response.json()
        if runtime == "ollama":
            # Ollama reports nanoseconds. Everything before generation is the wait for the first token.
            metrics = {
                "output_tokens": data["eval_count"],
                "tokens_per_second": data["eval_count"] / data["eval_duration"] * 1e9,
                "time_to_first_token_seconds": (data["total_duration"] - data["eval_duration"]) / 1e9,
            }
        else:
            stats = data["stats"]
            metrics = {
                "output_tokens": stats["total_output_tokens"],
                "tokens_per_second": stats["tokens_per_second"],
                "time_to_first_token_seconds": stats["time_to_first_token_seconds"],
            }
        if not (metrics["output_tokens"] > 0 and metrics["tokens_per_second"] > 0 and metrics["time_to_first_token_seconds"] >= 0):
            raise ValueError("Invalid benchmark metrics")
        return metrics
    except (requests.RequestException, ValueError, KeyError, TypeError, ZeroDivisionError) as exc:
        runtime_name = "Ollama" if runtime == "ollama" else "LM Studio"
        raise RuntimeConnectionError(f"{runtime_name} did not return benchmark metrics. Check the server and selected model.") from exc
