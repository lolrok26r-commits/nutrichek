"""SSL context that trusts the system certificate store.

On macOS the Python bundled inside the app looked for an OpenSSL CA file that the bundle did not
contain, so every HTTPS request failed with CERTIFICATE_VERIFY_FAILED. `truststore` reads the
system store instead (Keychain on macOS, the certificate store on Windows), so certificate checks
keep working without being disabled. `certifi` is the fallback.
"""
from __future__ import annotations

import logging
import ssl
import time
import urllib.request

log = logging.getLogger("nutrichek")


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


_CONTEXTS: list[ssl.SSLContext] | None = None


def _contexts() -> list[ssl.SSLContext]:
    """Every SSL context worth trying, best first: the system store, certifi, then the default.

    Built once: loading the system store and the certifi bundle on every request (balance, prices,
    key check, updates) was pure overhead.
    """
    global _CONTEXTS
    if _CONTEXTS is not None:
        return _CONTEXTS
    out: list[ssl.SSLContext] = []
    try:
        import truststore

        out.append(truststore.SSLContext(ssl.PROTOCOL_TLS_CLIENT))
    except Exception:
        pass
    try:
        import certifi

        out.append(ssl.create_default_context(cafile=certifi.where()))
    except Exception:
        pass
    out.append(ssl.create_default_context())
    _CONTEXTS = out
    return out


def urlopen(req: urllib.request.Request, timeout: float = 60, attempts: int = 3):
    """Open a URL, retrying a few times and switching the SSL context after a certificate error.

    TLS handshakes to the GitHub asset CDN now and then fail with "unable to get local issuer
    certificate" (the chain the server sends can miss an intermediate). A retry — or the same
    request through certifi / the plain store — almost always gets through, so the in-app update
    stops looking like "check your internet".
    """
    last: Exception | None = None
    for attempt in range(1, max(1, attempts) + 1):
        for ctx in _contexts():
            try:
                return urllib.request.urlopen(req, timeout=timeout, context=ctx)
            except ssl.SSLCertVerificationError as exc:
                last = exc                      # maybe another store knows the chain: try the next one
            except Exception as exc:
                last = exc
                break                           # a real network error: only a fresh attempt may help
        if attempt < attempts:
            time.sleep(0.6 * attempt)
    log.warning("urlopen failed for %s: %s", getattr(req, "full_url", req), last)
    raise last if last is not None else OSError("urlopen failed")
