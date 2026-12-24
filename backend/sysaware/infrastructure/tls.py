import os
import subprocess
from pathlib import Path


def ensure_certificate(folder: Path, address: str) -> tuple[str, str]:
    """Return the certificate and key files for this address, making a self-signed pair when needed."""
    cert, key = folder / f"{address}.crt", folder / f"{address}.key"
    folder.mkdir(parents=True, exist_ok=True, mode=0o700)
    try:
        if cert.exists() and key.exists():
            week = str(7 * 24 * 3600)
            if subprocess.run(["openssl", "x509", "-in", cert, "-noout", "-checkend", week], capture_output=True).returncode == 0:
                return str(cert), str(key)
        # Create the key file first, so the key is never readable by other users.
        os.close(os.open(key, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600))
        subprocess.run([
            # Phones reject certificates that last much longer than a year.
            "openssl", "req", "-x509", "-nodes", "-days", "397",
            "-newkey", "ec", "-pkeyopt", "ec_paramgen_curve:prime256v1",
            "-subj", "/CN=SysAware", "-keyout", key, "-out", cert,
            "-addext", f"subjectAltName=DNS:localhost,IP:127.0.0.1,IP:{address}",
            "-addext", "extendedKeyUsage=serverAuth",
        ], check=True, capture_output=True, text=True)
    except FileNotFoundError as error:
        raise RuntimeError("SYSAWARE_HTTPS needs the openssl program. Install it, or unset SYSAWARE_HTTPS.") from error
    except subprocess.CalledProcessError as error:
        raise RuntimeError(f"Could not create the HTTPS certificate: {error.stderr}") from error
    return str(cert), str(key)
