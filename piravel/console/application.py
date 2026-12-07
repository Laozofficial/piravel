import sys

from piravel import __version__

HELP = f"""Piravel {__version__}

Usage:
  piravel <command> [options]

Available commands (planned):
  new <name>        Create a new Piravel project
  serve             Start the development server
  make:model        Create a new model
  make:controller   Create a new controller
  make:migration    Create a new migration
  migrate           Run the database migrations
  tinker            Interact with your application

Run `piravel <command> --help` for more on a command.
"""


def main(argv: list[str] | None = None) -> int:
    args = list(sys.argv[1:] if argv is None else argv)
    if not args or args[0] in {"-h", "--help", "help", "list"}:
        print(HELP)
        return 0
    if args[0] in {"-V", "--version", "version"}:
        print(f"Piravel {__version__}")
        return 0
    print(f"Command \"{args[0]}\" is not defined yet.", file=sys.stderr)
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
