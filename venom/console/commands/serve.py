import os

from venom.console import Command
from venom.support.project import NotAProject, basePath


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
            this.fail("uvicorn is not installed. Run: pip install uvicorn")
        host, port = this.option("host"), int(this.option("port"))
        os.environ["VENOM_BASE_PATH"] = str(root)
        reload = not this.option("no-reload")
        if reload:
            # Tells packages the app is booting under the reloading development server, so they may
            # refresh generated development files, such as VenomORM's model types, on each reload.
            os.environ["VENOM_DEV_SERVER"] = "1"
        this.info(f"Venom development server started: http://{host}:{port}")
        this.comment("Press Ctrl+C to stop.")
        this.newLine()
        uvicorn.run(
            "venom.foundation.asgi:create",
            factory=True,
            host=host,
            port=port,
            reload=reload,
            reload_dirs=[str(root)],
            log_level="info",
        )
        return 0
