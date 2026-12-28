"""Use the bundled executable when possible. Leave option parsing to Python."""
import os
import sys


def main() -> int:
    args = sys.argv[1:]
    if (args[:1] in (["find"], ["status"]) and not os.environ.get("SCUBA_RESEARCH_PYTHON")
            and all(not arg.startswith("-") or arg == "--json" for arg in args)):
        binary = os.path.join(os.path.dirname(__file__), "_blood")
        try:
            os.execv(binary, [binary, *args])
        except OSError:
            # A pure Python wheel or a filesystem that disallows execution.
            pass
    from .cli import main as python_main

    return python_main(args)


if __name__ == "__main__":
    raise SystemExit(main())
