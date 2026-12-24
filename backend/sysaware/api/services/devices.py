"""Connect a device with a one-time code instead of the API key."""
import hashlib
import secrets
import time

from sysaware.infrastructure import store

CODE_SECONDS = 300
TOKEN_PREFIX = "sadev_"

# Only the newest code works, so showing a new QR code cancels the previous one.
_pending: tuple[str, float] | None = None

def _hash(value: str) -> str:
    return hashlib.sha256(value.encode()).hexdigest()

def create_code() -> str:
    global _pending
    code = secrets.token_urlsafe(24)
    _pending = (code, time.monotonic() + CODE_SECONDS)
    return code

def use_code(code: str) -> bool:
    """Accept a valid code once."""
    global _pending
    if _pending is None or time.monotonic() > _pending[1] or not secrets.compare_digest(code.encode(), _pending[0].encode()):
        return False
    _pending = None
    return True

def add_device(name: str) -> str:
    """Save a device and return its token. Only the hash is stored."""
    token = TOKEN_PREFIX + secrets.token_urlsafe(32)
    store.add_device(_hash(token), name)
    return token

def is_device_token(token: str | None) -> bool:
    return bool(token and token.startswith(TOKEN_PREFIX)) and store.is_device(_hash(token))
