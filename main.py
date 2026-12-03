"""NutriChek entry point: creates the pywebview window and exposes the Python API to JS."""
from __future__ import annotations

import argparse
import sys

import webview

from backend import __version__
from backend.api import Api
from backend.paths import app_data_dir, resource_path
from backend.themeboot import write_boot_script


def main() -> int:
    parser = argparse.ArgumentParser(description="NutriChek")
    parser.add_argument("--debug", action="store_true", help="open developer tools")
    args = parser.parse_args()

    api = Api()
    theme = api._settings.get("theme")
    write_boot_script(resource_path("web/boot.js"), theme)      # the page starts dark when it should: no white flash
    window = webview.create_window(
        title="NutriChek",
        url=resource_path("web/index.html"),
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
