import re
from datetime import datetime

from piravel.console.commands.make.generator import GeneratorCommand, studly
from piravel.console.commands.orm import RequiresSnakeorm


class MakeMigrationCommand(RequiresSnakeorm, GeneratorCommand):
    signature = (
        "make:migration {name : The name of the migration, like create_posts_table}"
        " {--create= : The table to be created}"
        " {--table= : The table to migrate}"
    )
    description = "Create a new migration file"
    type = "Migration"

    def handle(this) -> int:
        name = this.argument("name").strip().lower().replace("-", "_")
        if not re.match(r"^[a-z_][a-z0-9_]*$", name):
            this.fail(f"\"{name}\" is not a valid migration name. Use snake_case, like add_slug_to_posts_table.")
        create, table = this.option("create"), this.option("table")
        if not create and not table:
            match = re.match(r"^create_(\w+?)_table$", name) or re.match(r"^create_(\w+)$", name)
            if match:
                create = match.group(1)
            else:
                match = re.search(r"_(?:to|from|in|on)_(\w+?)_table$", name) or re.search(r"_(?:to|from|in|on)_(\w+)$", name)
                if match:
                    table = match.group(1)
        if create:
            stub, tableName = "migration.create.stub", create
        elif table:
            stub, tableName = "migration.update.stub", table
        else:
            stub, tableName = "migration.stub", ""
        stamp = datetime.now().strftime("%Y_%m_%d_%H%M%S")
        folder = this.root() / "database" / "migrations"
        folder.mkdir(parents=True, exist_ok=True)
        for existing in folder.glob(f"*_{name}.py"):
            this.fail(f"A migration named {name} already exists: {existing.name}")
        path = folder / f"{stamp}_{name}.py"
        path.write_text(this.render(stub, {"class": studly(name), "table": tableName}),
                        encoding="utf-8", newline="\n")
        this.info(f"Migration [database/migrations/{path.name}] created successfully.")
        return 0
