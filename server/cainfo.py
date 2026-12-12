import hashlib
import ssl
from pathlib import Path

CA_PATH = Path.home() / ".config" / "clipbridge" / "certs" / "ca.pem"


class CAError(Exception):
    pass


def read_ca_pem() -> str:
    """Return the CA's public certificate. Refuses anything that looks like a key."""
    try:
        pem = CA_PATH.read_text()
    except OSError as e:
        raise CAError(f"CA certificate not found at {CA_PATH}") from e
    if "PRIVATE KEY" in pem or pem.count("-----BEGIN CERTIFICATE-----") != 1:
        raise CAError("ca.pem must hold exactly one public certificate and no key")
    return pem


def fingerprint(pem: str) -> str:
    """SHA-256 of the certificate (DER form), as AB:CD:... in capitals."""
    der = ssl.PEM_cert_to_DER_cert(pem.strip())
    digest = hashlib.sha256(der).hexdigest().upper()
    return ":".join(digest[i:i + 2] for i in range(0, len(digest), 2))
