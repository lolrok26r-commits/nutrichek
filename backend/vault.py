"""Protects the API key with the Windows account (DPAPI), so config.json never holds it in plain text.

DPAPI ties the encrypted value to the current Windows user: the file is useless if copied to another PC or
account. On other systems (development, macOS) `default_vault()` returns None and the key stays as before.
"""
from __future__ import annotations

import base64
import sys
from typing import Protocol


class Vault(Protocol):
    def protect(self, text: str) -> str: ...
    def unprotect(self, token: str) -> str | None: ...


class WindowsVault:
    """Windows Data Protection API through ctypes (no extra packages)."""

    def __init__(self) -> None:
        import ctypes
        from ctypes import wintypes

        class Blob(ctypes.Structure):
            _fields_ = [("cbData", wintypes.DWORD), ("pbData", ctypes.POINTER(ctypes.c_char))]

        self._ct = ctypes
        self._Blob = Blob
        self._crypt32 = ctypes.WinDLL("crypt32", use_last_error=True)
        self._kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
        self._kernel32.LocalFree.argtypes = [ctypes.c_void_p]
        self._kernel32.LocalFree.restype = ctypes.c_void_p
        pblob = ctypes.POINTER(Blob)
        self._crypt32.CryptProtectData.argtypes = [
            pblob, wintypes.LPCWSTR, pblob, ctypes.c_void_p, ctypes.c_void_p, wintypes.DWORD, pblob,
        ]
        self._crypt32.CryptProtectData.restype = wintypes.BOOL
        self._crypt32.CryptUnprotectData.argtypes = [
            pblob, ctypes.c_void_p, pblob, ctypes.c_void_p, ctypes.c_void_p, wintypes.DWORD, pblob,
        ]
        self._crypt32.CryptUnprotectData.restype = wintypes.BOOL

    def _run(self, fn, data: bytes) -> bytes | None:
        ct = self._ct
        buf = ct.create_string_buffer(data, len(data))
        src = self._Blob(len(data), ct.cast(buf, ct.POINTER(ct.c_char)))
        out = self._Blob()
        if not fn(src, out):
            return None
        try:
            return ct.string_at(out.pbData, out.cbData)
        finally:
            self._kernel32.LocalFree(ct.cast(out.pbData, ct.c_void_p))

    def protect(self, text: str) -> str:
        raw = self._run(
            lambda src, out: self._crypt32.CryptProtectData(
                self._ct.byref(src), "NutriChek", None, None, None, 0, self._ct.byref(out)),
            text.encode("utf-8"),
        )
        if raw is None:
            raise OSError("CryptProtectData failed")
        return base64.b64encode(raw).decode("ascii")

    def unprotect(self, token: str) -> str | None:
        try:
            data = base64.b64decode(token)
        except Exception:
            return None
        raw = self._run(
            lambda src, out: self._crypt32.CryptUnprotectData(
                self._ct.byref(src), None, None, None, None, 0, self._ct.byref(out)),
            data,
        )
        return raw.decode("utf-8") if raw is not None else None


def default_vault() -> Vault | None:
    if sys.platform != "win32":
        return None
    try:
        vault = WindowsVault()
        if vault.unprotect(vault.protect("probe")) != "probe":
            return None
        return vault
    except Exception:
        return None
