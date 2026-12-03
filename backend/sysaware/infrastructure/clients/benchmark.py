import requests

from . import RuntimeConnectionError


def completion_token_count(model_id: str, runtime: str, host: str, port: int) -> int:
    """Make one bounded benchmark request and read the runtime's output token count."""
    prompt = "List the first twenty positive integers in order, one per line."
    if runtime == "ollama":
        path = "/api/chat"
        payload = {
            "model": model_id,
            "messages": [{"role": "user", "content": prompt}],
            "options": {"num_predict": 64, "temperature": 0},
            "stream": False,
        }
    else:
        path = "/api/v1/chat"
        payload = {
            "model": model_id,
            "input": prompt,
            "max_output_tokens": 64,
            "temperature": 0,
            "store": False,
            "stream": False,
        }

    url_host = f"[{host}]" if ":" in host and not host.startswith("[") else host
    try:
        response = requests.post(f"http://{url_host}:{port}{path}", json=payload, timeout=(5, 60), allow_redirects=False)
        response.raise_for_status()
        data = response.json()
        count = data["eval_count"] if runtime == "ollama" else data["stats"]["total_output_tokens"]
        if type(count) is not int or count <= 0:
            raise ValueError("Invalid output token count")
        return count
    except (requests.RequestException, ValueError, KeyError, TypeError) as exc:
        runtime_name = "Ollama" if runtime == "ollama" else "LM Studio"
        raise RuntimeConnectionError(f"{runtime_name} did not return benchmark metrics. Check the server and selected model.") from exc
