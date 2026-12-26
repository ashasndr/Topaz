import os
import re
import shlex
import subprocess
from dataclasses import dataclass
from decimal import Decimal, InvalidOperation

from topaz.errors import TopazError
from topaz.paths import buffer_path
from topaz.score import format_score, on_step

# marker used for error indications
MARKER = "#!!"

# everything after the last '|' is "<score>/<max> - <reasoning>"
SCORED = re.compile(
    r"^\s*(?P<score>-?\d+(?:\.\d+)?)\s*/\s*(?P<max>\d+(?:\.\d+)?)\s*"
    r"(?:-\s*(?P<reasoning>.*?))?\s*$"
)


@dataclass
class ParsedLine:
    """
        one buffer line resolved against the entry it belongs to.
    """

    text: str
    entry_index: int | None = None
    score: Decimal | None = None
    reasoning: str | None = None
    error: str | None = None

    @property
    def is_scored(self):
        return self.score is not None and self.error is None


def build_buffer(entries):
    return "".join(f"{entry.display()} | \n" for entry in entries)


def strip_markers(text):
    return [line for line in text.splitlines() if not line.lstrip().startswith(MARKER)]


def _parse_tail(tail, ranking):
    """
        returns (score, reasoning, error)
    """
    if not tail.strip():
        return None, None, None

    match = SCORED.match(tail)
    if match is None:
        return None, None, (
            f'expected "<score>/{format_score(ranking.max_score)} - <reasoning>"'
        )

    try:
        score = Decimal(match.group("score"))
        declared_max = Decimal(match.group("max"))
    except InvalidOperation:
        return None, None, (
            f'expected "<score>/{format_score(ranking.max_score)} - <reasoning>"'
        )

    shown = f'{match.group("score")}/{match.group("max")}'
    if declared_max != ranking.max_score:
        return None, None, (
            f'scale "{shown}" does not match max_score ({format_score(ranking.max_score)})'
        )
    if score > ranking.max_score:
        return None, None, (
            f'score "{shown}" is above max_score ({format_score(ranking.max_score)})'
        )
    if score < ranking.min_score:
        return None, None, (
            f'score "{shown}" is below min_score ({format_score(ranking.min_score)})'
        )
    if not on_step(score, ranking.min_score, ranking.step):
        return None, None, (
            f'score "{shown}" is not a multiple of step ({format_score(ranking.step)})'
        )

    reasoning = (match.group("reasoning") or "").strip() or None
    return score, reasoning, None


def _align(lines, entries):
    if len(lines) == len(entries):
        return list(range(len(entries)))

    displays = [entry.display() for entry in entries]
    mapping = []
    cursor = 0
    for line in lines:
        wanted = line.rpartition("|")[0].strip() if "|" in line else line.strip()
        found = None
        for candidate in range(cursor, len(displays)):
            if displays[candidate] == wanted:
                found = candidate
                cursor = candidate + 1
                break
        mapping.append(found)
    return mapping


def parse_buffer(text, entries, ranking):
    """
        resolve every buffer line against its entry and grab its scores
    """
    lines = strip_markers(text)
    if len(lines) != len(entries):
        lines = [line for line in lines if line.strip()]

    mapping = _align(lines, entries)
    parsed = []
    for line, entry_index in zip(lines, mapping):
        if entry_index is None:
            parsed.append(
                ParsedLine(
                    text=line,
                    error="does not match any remaining track. restore the line as it was written, or delete it to drop the track",
                )
            )
            continue
        if "|" not in line:
            score, reasoning, error = None, None, (
                f'expected "<score>/{format_score(ranking.max_score)} - <reasoning>"'
            )
        else:
            score, reasoning, error = _parse_tail(line.rpartition("|")[2], ranking)
        parsed.append(
            ParsedLine(
                text=line,
                entry_index=entry_index,
                score=score,
                reasoning=reasoning,
                error=error,
            )
        )
    return parsed


def mark_errors(parsed):
    """
        rebuild buffer with #!! comments above each fucked up line
    """
    out = []
    for line in parsed:
        if line.error:
            out.append(f"{MARKER} {line.error}\n")
        out.append(f"{line.text}\n")
    return "".join(out)


def _open_tty():
    """
        the editor and the tie prompt need a terminal even when stdin is a pipe
    """
    try:
        return open("/dev/tty", "r+", encoding="utf-8")
    except OSError:
        return None


def run_editor(path, editor=None):
    """
        open the buffer in $EDITOR and wait for it.
    """
    import sys

    command = editor or os.environ.get("EDITOR") or "vi"
    argv = shlex.split(command) + [str(path)]

    # when stdin is a pipe the editor must not steal stdin
    terminal = None if sys.stdin.isatty() else _open_tty()
    stdin = terminal if terminal is not None else (
        None if sys.stdin.isatty() else subprocess.DEVNULL
    )
    try:
        result = subprocess.run(argv, stdin=stdin, check=False)
    except FileNotFoundError:
        raise TopazError(f"editor {command!r} not found; set $EDITOR") from None
    finally:
        if terminal is not None:
            terminal.close()

    if result.returncode != 0:
        raise TopazError(f"{command!r} exited with status {result.returncode}")


def _default_prompt(message):
    import sys

    terminal = None if sys.stdin.isatty() else _open_tty()
    try:
        stream = terminal or sys.stdin
        print(message, end="", file=sys.stderr, flush=True)
        answer = stream.readline()
    finally:
        if terminal is not None:
            terminal.close()
    return "" if answer is None else answer.strip()


def tie_groups(entries):
    """
        runs of consecutive entries sharing a score, in sorted order
    """
    groups = []
    current = []
    for entry in entries:
        if current and entry.score == current[-1].score:
            current.append(entry)
            continue
        if len(current) > 1:
            groups.append(current)
        current = [entry]
    if len(current) > 1:
        groups.append(current)
    return groups


def _ask_order(group, ranking, prompt):
    """
        ask for an order for ties
    """
    header = (
        f"{len(group)} tracks tied at {format_score(group[0].score)}"
        f"/{format_score(ranking.max_score)} — enter order (best first):"
    )
    listing = [f"  {i}) {entry.display()}" for i, entry in enumerate(group, 1)]
    message = "\n".join([header, *listing, "order> "])

    while True:
        answer = (prompt(message) or "").strip()
        if not answer:
            return list(group)
        parts = [part for part in re.split(r"[,\s]+", answer) if part]
        try:
            picks = [int(part) for part in parts]
        except ValueError:
            message = f"expected {len(group)} numbers, got {answer!r}\norder> "
            continue
        if sorted(picks) != list(range(1, len(group) + 1)):
            message = (
                f"expected each of 1-{len(group)} exactly once, got {answer!r}\norder> "
            )
            continue
        return [group[pick - 1] for pick in picks]


def resolve_ties(entries, ranking, prompt=None):
    groups = tie_groups(entries)
    if not groups:
        return list(entries)

    prompt = prompt or _default_prompt
    ordered = list(entries)
    for group in groups:
        start = ordered.index(group[0])
        replacement = _ask_order(group, ranking, prompt)
        ordered[start : start + len(group)] = replacement
    return ordered


def sort_and_place(entries, ranking, no_ties=False, prompt=None):
    """
        score descending, ties resolved, then placement 1-based in output order.
    """
    ordered = sorted(entries, key=lambda entry: entry.score, reverse=True)
    if not no_ties:
        ordered = resolve_ties(ordered, ranking, prompt)
    for placement, entry in enumerate(ordered, 1):
        entry.placement = placement
    return ordered


def rank(entries, ranking, editor=None, no_ties=False, recover=False, prompt=None, path=None):
    if ranking is None:
        raise TopazError("ranking needs a source profile with a [ranking] section")

    path = path or buffer_path()
    path.parent.mkdir(parents=True, exist_ok=True)

    if recover:
        if not path.exists():
            raise TopazError(f"nothing to recover: {path} does not exist")
    else:
        path.write_text(build_buffer(entries), encoding="utf-8")

    while True:
        before = path.read_text(encoding="utf-8")
        run_editor(path, editor)
        text = path.read_text(encoding="utf-8")

        parsed = parse_buffer(text, entries, ranking)
        if not any(line.error for line in parsed):
            break
        if text == before:
            raise TopazError("buffer still has errors and was not changed; aborting")
        path.write_text(mark_errors(parsed), encoding="utf-8")

    for line in parsed:
        if line.is_scored:
            entry = entries[line.entry_index]
            entry.score = line.score
            entry.reasoning = line.reasoning

    scored = [entries[line.entry_index] for line in parsed if line.is_scored]
    if not scored:
        raise TopazError("no scored lines in the buffer")
    return sort_and_place(scored, ranking, no_ties, prompt)
