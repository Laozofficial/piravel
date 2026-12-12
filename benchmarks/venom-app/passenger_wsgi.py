"""Entry point for Passenger: cPanel's "Setup Python App", Plesk and Apache with Passenger.

Point the hosting panel's Python app at this folder; Passenger imports `application` from here.
Plain Apache without Passenger: run `venom install:apache` on the server instead.
"""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from public.index import application  # noqa: E402
