import os

from piravel.console import Command
from piravel.support.project import NotAProject, basePath


class ServeCommand(Command):
    signature = (
        "serve {--host=127.0.0.1 : The host address to serve on}"
        " {--port=8000 : The port to serve on}"
        " {--no-reload : Do not restart when files change}"
    )
    description = "Serve the application on the development server"

    def handle(this) -> int:
        try:
            root = basePath()
        except NotAProject as e:
            this.fail(str(e))
        try:
            import uvicorn
        except ImportError:
            this.fail("uvicorn is not installed. Run: pip install piravel[server]")
        host, port = this.option("host"), int(this.option("port"))
        os.environ["PIRAVEL_BASE_PATH"] = str(root)
        this.info(f"Piravel development server started: http://{host}:{port}")
        this.comment("Press Ctrl+C to stop.")
        this.newLine()
        uvicorn.run(
            "piravel.foundation.asgi:create",
            factory=True,
            host=host,
            port=port,
            reload=not this.option("no-reload"),
            reload_dirs=[str(root)],
            log_level="info",
        )
        return 0
