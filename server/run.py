"""Start the sync server: `python -m server.run` (development) or `waitress-serve --call server.app:create_app`."""
from __future__ import annotations

import sys

from .app import main

if __name__ == "__main__":
    sys.exit(main())
