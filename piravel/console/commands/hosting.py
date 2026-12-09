"""install:apache: the files plain Apache (CGI + mod_rewrite) needs to run a Piravel app.

Hosts with Passenger (cPanel "Setup Python App") or mod_wsgi do not need this: they use
passenger_wsgi.py or public/index.py. Run it on the server itself, so the script's first
line points at that server's Python.
"""

from __future__ import annotations

import os
import stat
import sys
from pathlib import Path

from piravel.console import Command
from piravel.support.project import basePath

PUBLIC_HTACCESS = """# Written by `piravel install:apache`. Apache runs index.cgi for every URL that is not a real file.
Options -MultiViews -Indexes +ExecCGI
AddHandler cgi-script .cgi
DirectoryIndex index.cgi

<IfModule mod_rewrite.c>
    RewriteEngine On

    # Hand the Authorization header to the app (bearer tokens, basic auth)
    RewriteCond %{HTTP:Authorization} .
    RewriteRule .* - [E=HTTP_AUTHORIZATION:%{HTTP:Authorization}]

    # Files in public/ are served as they are; everything else goes to the app
    RewriteCond %{REQUEST_FILENAME} !-d
    RewriteCond %{REQUEST_FILENAME} !-f
    RewriteRule ^ index.cgi [L]
</IfModule>
"""

ROOT_HTACCESS = """# Written by `piravel install:apache --root`, for hosts where the domain cannot point at public/.
# Every request is forwarded into public/, so .env, app/ and storage/ are never reachable.
<IfModule mod_rewrite.c>
    RewriteEngine On
    RewriteRule ^(.*)$ public/$1 [L]
</IfModule>

<FilesMatch "^\\.">
    Require all denied
</FilesMatch>
"""

CGI_SCRIPT = '''#!{python}
"""Plain Apache entry point, written by `piravel install:apache`.

Apache starts this script once per request. The first line is the Python that runs it:
run the command again on the server if the project moves or its virtual environment changes.
"""

import sys
import traceback
from pathlib import Path

root = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(root))

try:
    from piravel.foundation.wsgi import runCgi
    from public.index import application
except Exception:
    traceback.print_exc()  # goes to Apache's error log
    sys.stdout.write("Status: 500 Internal Server Error\\r\\nContent-Type: text/plain\\r\\n\\r\\n"
                     "The application could not start. The reason is in the server's error log.\\n")
else:
    runCgi(application)
'''


class InstallApacheCommand(Command):
    signature = (
        "install:apache"
        " {--root : Also write a .htaccess in the project root that forwards every request into public/}"
        " {--python= : The Python for the script's first line (defaults to the one running this command)}"
        " {--force : Overwrite files that already exist}"
    )
    description = "Write public/index.cgi and the .htaccess files plain Apache hosting needs"

    def handle(this) -> int:
        root = basePath()
        python = this.option("python") or sys.executable
        files = {
            root / "public" / "index.cgi": CGI_SCRIPT.replace("{python}", str(python).replace("\\", "/")),
            root / "public" / ".htaccess": PUBLIC_HTACCESS,
        }
        if this.hasOption("root"):
            files[root / ".htaccess"] = ROOT_HTACCESS
        for path, content in files.items():
            relative = path.relative_to(root).as_posix()
            if path.exists() and not this.hasOption("force"):
                this.warn(f"  {relative} already exists, kept it (use --force to overwrite).")
                continue
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(content, encoding="utf-8", newline="\n")
            this.info(f"  Wrote {relative}")
        script = root / "public" / "index.cgi"
        if os.name != "nt":
            script.chmod(script.stat().st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)
        this.line("")
        this.line("Point the domain at public/ (or use --root), then open the site. Apache needs mod_cgi and mod_rewrite,")
        this.line("and AllowOverride must let .htaccess set Options. Prefer Passenger or mod_wsgi when the host offers them:")
        this.line("CGI starts the app once per request.")
        return 0
