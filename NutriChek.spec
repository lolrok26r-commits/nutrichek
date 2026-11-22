# -*- mode: python ; coding: utf-8 -*-
# PyInstaller spec for NutriChek.
#   Windows: pyinstaller NutriChek.spec   -> dist/NutriChek.exe
#   macOS:   pyinstaller NutriChek.spec   -> dist/NutriChek.app
import sys

from PyInstaller.utils.hooks import collect_data_files, collect_submodules

datas = [("web", "web")]
datas += collect_data_files("certifi")          # CA bundle for HTTPS requests
hiddenimports = (
    collect_submodules("webview.platforms")     # WebView2 on Windows, Cocoa/WebKit on macOS
    + collect_submodules("openai")
    + ["docx", "pypdf"]
)

a = Analysis(
    ["main.py"],
    pathex=["."],
    binaries=[],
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
            "CFBundleShortVersionString": "1.0.0",
            "NSHighResolutionCapable": True,
            "LSMinimumSystemVersion": "11.0",
            "NSAppTransportSecurity": {"NSAllowsArbitraryLoads": False},
        },
    )
