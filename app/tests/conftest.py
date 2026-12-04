"""The server's modules live in app/ and import each other by name, as in the image."""

import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

# server.py reads these at import time; keep the tests away from any real cache or zone.
os.environ.setdefault("USAGE_FILE", os.devnull)
os.environ.setdefault("TZ", "America/Chicago")
