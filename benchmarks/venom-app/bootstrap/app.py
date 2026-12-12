"""Build the application. `venom serve` and public/index.py both start here."""

from pathlib import Path

from venom import Application

app = Application(Path(__file__).resolve().parent.parent)
