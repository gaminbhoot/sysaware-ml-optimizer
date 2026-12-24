# SysAware Infrastructure Clients subpackage
import re

# "7B", "0.5b", "8x7B" or "270M", but not the "4b" in "4bit" or the "7b" in "27b".
MODEL_SIZE = re.compile(r"(?<![\d.])(?:(\d+)x)?(\d+(?:\.\d+)?)([bm])(?![a-z0-9])", re.IGNORECASE)


def params_from_name(name: str) -> int:
    """Read the parameter count from a model name, or return 0."""
    match = MODEL_SIZE.search(name)
    if not match:
        return 0
    experts, number, unit = match.groups()
    return round(int(experts or 1) * float(number) * (1e9 if unit in "bB" else 1e6))


class RuntimeConnectionError(ConnectionError):
    """The configured inference runtime did not return a usable response."""
