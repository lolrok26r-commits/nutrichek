# -*- mode: python ; coding: utf-8 -*-
# PyInstaller spec for NutriChek.
#   Windows: pyinstaller NutriChek.spec   -> dist/NutriChek.exe
#   macOS:   pyinstaller NutriChek.spec   -> dist/NutriChek.app
import sys

from PyInstaller.utils.hooks import collect_data_files, collect_dynamic_libs, collect_submodules


def _safe(fn, *args):
    """Optional packages must never break the build."""
    try:
        return fn(*args)
    except Exception:
        return []


datas = [("web", "web")]
datas += collect_data_files("certifi")          # CA bundle for HTTPS requests
datas += _safe(collect_data_files, "reportlab")  # PDF export
datas += _safe(collect_data_files, "pypdfium2")  # OCR: drawing PDF pages
datas += _safe(collect_data_files, "pypdfium2_raw")
binaries = _safe(collect_dynamic_libs, "pypdfium2_raw")
# `truststore` imports the platform backend dynamically, so PyInstaller has to be told about it.
_hidden_trust = ["truststore", "truststore._api"]
if sys.platform == "darwin":
    _hidden_trust.append("truststore._macos")
elif sys.platform == "win32":
    _hidden_trust.append("truststore._windows")
else:
    _hidden_trust.append("truststore._openssl")
hiddenimports = (
    collect_submodules("webview.platforms")     # WebView2 on Windows, Cocoa/WebKit on macOS
    + collect_submodules("openai")
    + _safe(collect_submodules, "reportlab")
    + _hidden_trust
    + ["docx", "pypdf", "openpyxl", "et_xmlfile", "pypdfium2"]
)
if sys.platform == "win32":                     # Windows OCR (optional, see requirements-ocr.txt)
    hiddenimports += _safe(collect_submodules, "winrt")
    for _name in (
        "winrt.runtime", "winrt.system", "winrt.windows.foundation", "winrt.windows.foundation.collections",
        "winrt.windows.globalization", "winrt.windows.graphics.imaging", "winrt.windows.media.ocr",
        "winrt.windows.storage.streams",
    ):
        try:
            __import__(_name)
            hiddenimports.append(_name)
        except Exception:
            pass

a = Analysis(
    ["main.py"],
    pathex=["."],
    binaries=binaries,
    datas=datas,
    hiddenimports=hiddenimports,
    hookspath=[],
    runtime_hooks=[],
    excludes=["tkinter", "pytest", "unittest.mock"],
    noarchive=False,
)
pyz = PYZ(a.pure)

IS_MAC = sys.platform == "darwin"

exe = EXE(
    pyz,
    a.scripts,
    [] if IS_MAC else a.binaries,
    [] if IS_MAC else a.datas,
    [],
    exclude_binaries=IS_MAC,
    name="NutriChek",
    icon=None if IS_MAC else "assets/icon.ico",
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    runtime_tmpdir=None,
    console=False,          # no black console window
    disable_windowed_traceback=False,
)

if IS_MAC:
    coll = COLLECT(exe, a.binaries, a.datas, strip=False, upx=False, name="NutriChek")
    app = BUNDLE(
        coll,
        name="NutriChek.app",
        icon="assets/icon.icns",
        bundle_identifier="app.nutrichek.desktop",
        info_plist={
            "CFBundleDisplayName": "NutriChek",
            "CFBundleShortVersionString": "1.3.66",
            "NSHighResolutionCapable": True,
            "LSMinimumSystemVersion": "11.0",
            "NSAppTransportSecurity": {"NSAllowsArbitraryLoads": False},
        },
    )

