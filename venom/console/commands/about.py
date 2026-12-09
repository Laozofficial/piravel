import platform
import sys

from venom import __version__
from venom.console import Command


class AboutCommand(Command):
    signature = "about"
    description = "Display basic information about your application"

    def handle(this) -> None:
        import venom_console

        this.table(
            ["Component", "Version"],
            [
                ["Venom", __version__],
                ["venom-console", venom_console.__version__],
                ["Python", platform.python_version()],
                ["Platform", f"{platform.system()} {platform.release()}"],
                ["Executable", sys.executable],
            ],
        )
