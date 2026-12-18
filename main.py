"""NutriChek entry point: creates the pywebview window and exposes the Python API to JS."""
from __future__ import annotations

import argparse
import os
import sys

import webview

from backend import __version__
from backend.api import Api
from backend.paths import app_data_dir, resource_path
from backend.themeboot import write_boot_script


def _selftest() -> int:
    """Verify that the packaged build can import the GUI stack and find its web assets."""
    if sys.platform == "darwin":
        import webview.platforms.cocoa  # noqa: F401  (proves PyObjC/WebKit were bundled)
    for name in ("web/index.html", "web/style.css", "web/fx.css", "web/fx.js",
                 "web/app.js", "web/boot.js", "web/continuity.js", "web/continuity.css", "web/controls.js", "web/controls.css", "web/botanical.js", "web/botanical.css"):
        path = resource_path(name)
        if not os.path.exists(path):
            print("SELFTEST FAIL missing:", path)
            return 1
    result = Api().bootstrap()
    if not isinstance(result, dict) or not result.get("ok"):
        print("SELFTEST FAIL bootstrap:", result)
        return 1
    print("SELFTEST OK", __version__)
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description="NutriChek")
    parser.add_argument("--debug", action="store_true", help="open developer tools")
    parser.add_argument("--selftest", action="store_true", help="check the build and exit")
    args = parser.parse_args()

    if args.selftest:
        return _selftest()

    api = Api()
    theme = api._settings.get("theme")
    write_boot_script(resource_path("web/boot.js"), theme)      # the page starts dark when it should: no white flash
    window = webview.create_window(
        title="NutriChek",
        url=f"{resource_path('web/index.html')}?v={__version__}",
        js_api=api,
        width=1320,
        height=860,
        min_size=(1000, 640),
        background_color="#0E1117" if theme == "dark" else "#FFFFFF",
        text_select=True,
    )
    api.attach_window(window)
    storage = app_data_dir() / "webview"
    storage.mkdir(parents=True, exist_ok=True)
    webview.start(debug=args.debug, private_mode=False, storage_path=str(storage))
    return 0


if __name__ == "__main__":
    sys.exit(main())
