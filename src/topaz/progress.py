"""
    small stderr progress bar for downloads, video exports, any other long operations to be added. silent if stderr isnt a terminal

    disable it with --no-progress or TOPAZ_NO_PROGRESS=1 in the env
"""

import os
import sys

_override = None


FILLED_CHAR = "!"
EMPTY_CHAR = "."
DEFAULT_WIDTH = 48

def set_enabled(value):
    """
        none = auto (tty detection), true/false = force
    """
    global _override
    _override = value


def enabled():
    if _override is not None:
        return _override
    if os.environ.get("TOPAZ_NO_PROGRESS"):
        return False
    return sys.stderr.isatty()


class Bar:
    """
        one stderr line, rewritten in place
    """

    def __init__(self, label, width=DEFAULT_WIDTH):
        self.label = label
        self.width = width
        self.active = enabled()
        self.last = ""

    def update(self, fraction, note=""):
        if not self.active:
            return
        fraction = min(max(fraction, 0.0), 1.0)
        filled = round(self.width * fraction)
        bar = FILLED_CHAR * filled + EMPTY_CHAR * (self.width - filled)
        line = f"\r{self.label} [{bar}] {fraction * 100:3.0f}% {note}"
        print(line.ljust(len(self.last)), end="", file=sys.stderr, flush=True)
        self.last = line

    def close(self):
        if self.active and self.last:
            print(file=sys.stderr)
            self.last = ""
