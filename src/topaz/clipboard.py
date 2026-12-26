import shutil
import subprocess

from topaz.errors import TopazError

# (binary, paste argv, copy argv)
TOOLS = (
    ("wl-paste", ["wl-paste", "--no-newline"], ["wl-copy"]),
    ("xclip", ["xclip", "-selection", "clipboard", "-o"],
     ["xclip", "-selection", "clipboard", "-i"]),
    ("xsel", ["xsel", "--clipboard", "--output"], ["xsel", "--clipboard", "--input"]),
    ("pbpaste", ["pbpaste"], ["pbcopy"]),
)

# to avoid cases where it cant reach compositor
TIMEOUT_S = 5

MISSING = "no clipboard tool found. install wl-clipboard, xclip or xsel, or use -f/-F to read/write files instead"

def NOREP(copy_arg):
    return f"{copy_arg} did not respond within {TIMEOUT_S}s. make sure the display server (e.g. wayland, x11) is reachable? use -F/-f FILE to write/read output to a file instead"


def _tool():
    for binary, paste_argv, copy_argv in TOOLS:
        if shutil.which(binary):
            return paste_argv, copy_argv
    return None


def available():
    return _tool() is not None


def paste():
    """
        read the clipboard as text
    """
    tool = _tool()
    if tool is None:
        raise TopazError(MISSING)
    paste_argv, _ = tool
    try:
        result = subprocess.run(
            paste_argv, capture_output=True, text=True, check=False, timeout=TIMEOUT_S
        )
    except subprocess.TimeoutExpired:
        raise TopazError(NOREP(paste_argv[0]))
    if result.returncode != 0:
        raise TopazError(
            f"{paste_argv[0]} failed: {result.stderr.strip() or result.returncode}"
        )
    return result.stdout


def copy(text):
    """
        write text to the clipboard
    """
    tool = _tool()
    if tool is None:
        raise TopazError(MISSING)
    _, copy_argv = tool
    try:
        result = subprocess.run(
            copy_argv, input=text, text=True, check=False, timeout=TIMEOUT_S
        )
    except subprocess.TimeoutExpired:
        raise TopazError(NOREP(copy_argv[0])) from None
    if result.returncode != 0:
        raise TopazError(f"{copy_argv[0]} failed with status {result.returncode}")
