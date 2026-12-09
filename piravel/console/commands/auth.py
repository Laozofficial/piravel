"""Auth-related console commands: key:generate, make:auth, install:api, passport:install,
passport:client, auth:clear-resets, session:table."""

from __future__ import annotations

import base64
import re
import secrets
from datetime import datetime
from pathlib import Path

from piravel.console import Command
from piravel.console.commands.make.generator import STUBS
from piravel.console.commands.orm import RequiresSnakeorm
from piravel.support.project import NotAProject, basePath, bootApplication


class ProjectCommand(Command):
    def root(this) -> Path:
        try:
            return basePath()
        except NotAProject as error:
            this.fail(str(error))
            raise

    def render(this, stub: str, replacements: dict[str, str] | None = None) -> str:
        source = (STUBS / stub).read_text(encoding="utf-8")
        for key, value in (replacements or {}).items():
            source = re.sub(r"\{\{\s*" + re.escape(key) + r"\s*\}\}", value, source)
        return source

    def writeFile(this, relativePath: str, content: str, force: bool = False) -> bool:
        path = this.root() / relativePath
        if path.exists() and not force:
            this.comment(f"Skipped {relativePath} (already exists; use --force to overwrite).")
            return False
        path.parent.mkdir(parents=True, exist_ok=True)
        this._ensurePackage(path.parent)
        path.write_text(content, encoding="utf-8", newline="\n")
        this.info(f"Created {relativePath}")
        return True

    def writeMigration(this, name: str, stub: str, replacements: dict[str, str] | None = None, offsetSeconds: int = 0) -> bool:
        folder = this.root() / "database" / "migrations"
        folder.mkdir(parents=True, exist_ok=True)
        if list(folder.glob(f"*_{name}.py")):
            this.comment(f"Skipped migration {name} (already exists).")
            return False
        stamp = datetime.now().strftime("%Y_%m_%d_%H%M%S")
        if offsetSeconds:
            stamp = stamp[:-2] + f"{(int(stamp[-2:]) + offsetSeconds) % 60:02d}"
        path = folder / f"{stamp}_{name}.py"
        path.write_text(this.render(stub, {"class": _studly(name), **(replacements or {})}), encoding="utf-8", newline="\n")
        this.info(f"Created database/migrations/{path.name}")
        return True

    def _ensurePackage(this, folder: Path) -> None:
        root = this.root()
        current = folder
        while current != root and root in current.parents:
            init = current / "__init__.py"
            if not init.exists() and current.name not in ("views", "migrations", "css", "js") and "resources" not in current.parts \
                    and "database" not in current.parts:
                init.write_text("", encoding="utf-8")
            current = current.parent

    def appendExport(this, packageFolder: str, className: str) -> None:
        init = this.root() / packageFolder / "__init__.py"
        line = f"from .{className} import {className}\n"
        existing = init.read_text(encoding="utf-8") if init.exists() else ""
        if line not in existing:
            init.parent.mkdir(parents=True, exist_ok=True)
            init.write_text(existing + line, encoding="utf-8")


class KeyGenerateCommand(ProjectCommand):
    signature = "key:generate {--show : Display the key instead of modifying files} {--force : Overwrite an existing key}"
    description = "Set the application key"

    def handle(this) -> int:
        key = generateKey()
        if this.option("show"):
            this.line(key)
            return 0
        envPath = this.root() / ".env"
        if not envPath.is_file():
            this.fail("No .env file found. Copy .env.example to .env first.")
        text = envPath.read_text(encoding="utf-8")
        match = re.search(r"^APP_KEY=(.*)$", text, re.MULTILINE)
        if match and match.group(1).strip() and not this.option("force"):
            this.error("An application key is already set. Use --force to replace it.")
            return 1
        if match:
            text = text[: match.start()] + f"APP_KEY={key}" + text[match.end():]
        else:
            text = text.rstrip("\n") + f"\nAPP_KEY={key}\n"
        envPath.write_text(text, encoding="utf-8", newline="\n")
        this.info("Application key set successfully.")
        return 0


def generateKey() -> str:
    return "base64:" + base64.b64encode(secrets.token_bytes(32)).decode("ascii")


class MakeAuthCommand(RequiresSnakeorm, ProjectCommand):
    signature = ("make:auth {--views : Only write the views} {--no-views : Skip the views}"
                 " {--force : Overwrite existing files}")
    description = "Scaffold login, registration and password reset: controllers, views, routes and migrations"

    def handle(this) -> int:
        force = bool(this.option("force"))
        onlyViews = bool(this.option("views"))
        if not onlyViews:
            this.writeFile("app/Models/User.py", this.render("auth/User.stub"), force)
            this.appendExport("app/Models", "User")
            for className in ("LoginController", "RegisterController", "ForgotPasswordController", "ResetPasswordController"):
                this.writeFile(f"app/Http/Controllers/Auth/{className}.py", this.render(f"auth/{className}.stub"), force)
                this.appendExport("app/Http/Controllers/Auth", className)
            this.writeMigration("create_users_table", "auth/create_users_table.stub")
            this.writeMigration("create_sessions_table", "auth/create_sessions_table.stub", offsetSeconds=1)
            this._writeConfig("auth", "auth/config_auth.stub", force)
            this._writeConfig("hashing", "auth/config_hashing.stub", force)
            this._writeConfig("session", "auth/config_session.stub", force)
            this._addRoutes()
        if not this.option("no-views"):
            for name in ("layouts/guest", "auth/login", "auth/register", "auth/forgot-password", "auth/reset-password", "home"):
                this.writeFile(f"resources/views/{name}.blade.html", this.render(f"auth/views/{name.replace('/', '.')}.stub"), force)
        this.newLine()
        this.info("Authentication scaffolding generated successfully.")
        this.comment("Next: piravel migrate, then open /register.")
        return 0

    def _writeConfig(this, name: str, stub: str, force: bool) -> None:
        path = this.root() / "config" / f"{name}.py"
        if path.exists() and not force:
            return
        this.writeFile(f"config/{name}.py", this.render(stub), force)

    def _addRoutes(this) -> None:
        routes = this.root() / "routes" / "web.py"
        existing = routes.read_text(encoding="utf-8") if routes.exists() else ""
        if "Auth.routes()" in existing:
            return
        addition = ("\n# Login, registration and password reset. Controllers live in app/Http/Controllers/Auth.\n"
                    "Auth.routes()\n"
                    "Route.get('/home', lambda: view('home')).middleware('auth').name('home')\n")
        importLine = "from piravel import Auth, Route, view\n"
        if "from piravel import" in existing:
            existing = re.sub(r"^from piravel import ([^\n]+)$",
                              lambda match: "from piravel import " + ", ".join(sorted(set(
                                  [name.strip() for name in match.group(1).split(",")] + ["Auth", "Route", "view"]))),
                              existing, count=1, flags=re.MULTILINE)
        else:
            existing = importLine + "\n" + existing
        routes.write_text(existing.rstrip("\n") + "\n" + addition, encoding="utf-8", newline="\n")
        this.info("Added Auth.routes() to routes/web.py")


class InstallApiCommand(RequiresSnakeorm, ProjectCommand):
    signature = "install:api {--force : Overwrite existing files}"
    description = "Set up Sanctum API tokens: the personal_access_tokens migration and the api guard"

    def handle(this) -> int:
        this.writeMigration("create_personal_access_tokens_table", "auth/create_personal_access_tokens_table.stub")
        this._ensureApiGuard()
        this.info("API scaffolding installed. Run `piravel migrate`, add HasApiTokens to your User model, "
                  "and guard routes with .middleware('auth:api').")
        return 0

    def _ensureApiGuard(this) -> None:
        configPath = this.root() / "config" / "auth.py"
        if not configPath.exists():
            this.writeFile("config/auth.py", this.render("auth/config_auth.stub"))
            return
        text = configPath.read_text(encoding="utf-8")
        if "'sanctum'" in text or '"sanctum"' in text:
            return
        marker = "'guards': {"
        if marker in text:
            text = text.replace(marker, marker + "\n        'api': {'driver': 'sanctum', 'provider': 'users'},", 1)
            configPath.write_text(text, encoding="utf-8", newline="\n")
            this.info("Added the `api` guard (sanctum) to config/auth.py")


class PassportInstallCommand(RequiresSnakeorm, ProjectCommand):
    signature = "passport:install {--force : Overwrite existing files}"
    description = "Set up the Passport OAuth2 server: migrations, the api guard, a personal access client and a password grant client"

    def handle(this) -> int:
        created = this.writeMigration("create_oauth_tables", "auth/create_oauth_tables.stub")
        configPath = this.root() / "config" / "auth.py"
        if configPath.exists():
            text = configPath.read_text(encoding="utf-8")
            if "'passport'" not in text:
                if "'api': {'driver': 'sanctum'" in text:
                    text = text.replace("'api': {'driver': 'sanctum'", "'api': {'driver': 'passport'", 1)
                else:
                    text = text.replace("'guards': {", "'guards': {\n        'api': {'driver': 'passport', 'provider': 'users'},", 1)
                configPath.write_text(text, encoding="utf-8", newline="\n")
                this.info("The `api` guard in config/auth.py now uses passport")
        else:
            this.writeFile("config/auth.py", this.render("auth/config_auth.stub").replace(
                "'api': {'driver': 'sanctum', 'provider': 'users'}", "'api': {'driver': 'passport', 'provider': 'users'}"))
        if created:
            this.comment("Run `piravel migrate`, then `piravel passport:install` again to create the default clients.")
            return 0
        this._createClients()
        return 0

    def _createClients(this) -> None:
        from piravel_auth.passport import ClientRepository, OAuthClient

        bootApplication()
        try:
            OAuthClient.query().count()
        except Exception:
            this.comment("The oauth tables are not migrated yet. Run `piravel migrate`, then `piravel passport:install` again.")
            return
        clients = ClientRepository()
        if OAuthClient.query().where("personal_access_client", True).exists():
            this.comment("Default clients already exist.")
            return
        personal, _secret = clients.createPersonalAccessClient(None, "Personal Access Client", "http://localhost")
        this.info(f"Personal access client created: {personal.id}")
        password, secret = clients.createPasswordGrantClient(None, "Password Grant Client", "http://localhost")
        this.info(f"Password grant client created: {password.id}")
        this.line(f"Client secret (shown once): {secret}")
        this.comment("Add `Passport.routes()` to routes/web.py and HasPassportTokens to your User model.")


class PassportClientCommand(RequiresSnakeorm, ProjectCommand):
    signature = ("passport:client {--name= : The client name} {--redirect= : The redirect URI(s), comma separated}"
                 " {--user= : The owning user id} {--public : A public client (PKCE, no secret)}"
                 " {--personal : A personal access client} {--password : A password grant client}")
    description = "Create an OAuth client"

    def handle(this) -> int:
        from piravel_auth.passport import ClientRepository

        bootApplication()
        name = this.option("name") or this.ask("What should we name the client?", "My Client")
        redirect = this.option("redirect") or ("http://localhost" if (this.option("personal") or this.option("password"))
                                               else this.ask("Where should we redirect the request after authorization?", "http://localhost/callback"))
        clients = ClientRepository()
        if this.option("personal"):
            client, secret = clients.createPersonalAccessClient(this.option("user"), name, redirect)
        elif this.option("password"):
            client, secret = clients.createPasswordGrantClient(this.option("user"), name, redirect)
        else:
            client, secret = clients.create(this.option("user"), name, redirect.split(","), confidential=not this.option("public"))
        this.info("New client created successfully.")
        this.line(f"Client ID: {client.id}")
        if secret:
            this.line(f"Client secret (shown once): {secret}")
        return 0


class AuthClearResetsCommand(ProjectCommand):
    signature = "auth:clear-resets {name? : The password broker}"
    description = "Flush expired password reset tokens"

    def handle(this) -> int:
        from piravel_auth import Password

        bootApplication()
        Password.broker(this.argument("name")).getRepository().deleteExpired()
        this.info("Expired reset tokens cleared successfully.")
        return 0


class SessionTableCommand(RequiresSnakeorm, ProjectCommand):
    signature = "session:table"
    description = "Create a migration for the sessions database table"

    def handle(this) -> int:
        this.writeMigration("create_sessions_table", "auth/create_sessions_table.stub")
        return 0


def _studly(name: str) -> str:
    return "".join(part[:1].upper() + part[1:] for part in re.split(r"[_\-\s]+", name) if part)
