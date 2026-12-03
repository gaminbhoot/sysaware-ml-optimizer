from collections.abc import Iterator, Mapping
from typing import Any, Generator

try:
    import torch
except ImportError:
    torch = None

def _iter_weight_values(value: Any) -> Iterator[Any]:
    if isinstance(value, Mapping):
        for child in value.values():
            yield from _iter_weight_values(child)
    elif isinstance(value, (list, tuple)):
        for child in value:
            yield from _iter_weight_values(child)
    else:
        yield value


def diagnostic_generator(model: Any) -> Generator[dict[str, Any], None, None]:
    """Inspect model parameters for float32 weights."""
    yield {"status": "analyzing", "message": "Analyzing data type efficiency..."}
    
    findings = []

    if isinstance(model, Mapping):
        for key in ("state_dict", "model_state_dict"):
            state = model.get(key)
            if isinstance(state, Mapping):
                model = state
                break

    weights = model.parameters() if hasattr(model, "parameters") else _iter_weight_values(model)
    if torch is not None and any(getattr(weight, "dtype", None) == torch.float32 for weight in weights):
        findings.append({
            "type": "dtype_inefficiency",
            "severity": "warning",
            "message": "Model contains float32 parameters. Converting compatible weights to float16 or bfloat16 halves their storage requirements.",
            "impact": "High"
        })
    
    yield {"status": "complete", "findings": findings}
