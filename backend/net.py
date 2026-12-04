"""SSL context that trusts the system certificate store.

On macOS the Python bundled inside the app looked for an OpenSSL CA file that the bundle did not
contain, so every HTTPS request failed with CERTIFICATE_VERIFY_FAILED. `truststore` reads the
system store instead (Keychain on macOS, the certificate store on Windows), so certificate checks
keep working without being disabled. `certifi` is the fallback.
"""
from __future__ import annotations

import ssl


def ssl_context() -> ssl.SSLContext:
    try:
        import truststore

        return truststore.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
    except Exception:
        pass
    try:
        import certifi

        return ssl.create_default_context(cafile=certifi.where())
    except Exception:
        return ssl.create_default_context()