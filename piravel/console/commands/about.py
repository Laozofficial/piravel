import platform
import sys

from piravel import __version__
from piravel.console import Command


class AboutCommand(Command):
    signature = "about"
    description = "Display basic information about your application"

    def handle(this) -> None:
        import piravel_console

        this.table(
            ["Component", "Version"],
            [
                ["Piravel", __version__],
                ["piravel-console", piravel_console.__version__],
                ["Python", platform.python_version()],
                ["Platform", f"{platform.system()} {platform.release()}"],
                ["Executable", sys.executable],
            ],
        )
