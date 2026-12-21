"""
    cli entry point
"""

import sys

from topaz import __version__


def main(argv: list[str] | None = None) -> int:
    argv = sys.argv[1:] if argv is None else argv
    if argv and argv[0] == "--version":
        print(f"topaz {__version__}")
        return 0
    print("topaz: not implemented yet", file=sys.stderr)
    return 1
