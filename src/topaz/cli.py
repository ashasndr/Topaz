"""
    cli entry point
"""

import argparse
import sys

from topaz import __version__, clipboard, progress
from topaz.dataset import DEFAULT_LIST_SEPARATOR, read_csv, write_csv
from topaz.errors import TopazError
from topaz.export_text import render_text
from topaz.export_video import VideoExport, render_video
from topaz.importer import filter_by_date, import_text, month_bounds, month_title
from topaz.media import download_missing
from topaz.paths import last_dataset_path
from topaz.profile import load_export, load_source
from topaz.rank import rank

# stands in for a target in the ordered io list
CLIPBOARD = "<clipboard>"
STDOUT = "<stdout>"


class Ordered(argparse.Action):
    """
        record flags in the order of how they were declared, so -x and -F can be paired the way they were typed
    """

    def __call__(self, parser, namespace, values, option_string=None):
        if getattr(namespace, "io_order", None) is None:
            namespace.io_order = []
        namespace.io_order.append((self.dest, values))
        current = getattr(namespace, self.dest, None) or []
        current.append(values)
        setattr(namespace, self.dest, current)


class OrderedFlag(Ordered):
    """
        the same for a flag that takes no value
    """

    def __init__(self, option_strings, dest, **kwargs):
        super().__init__(option_strings, dest, nargs=0, **kwargs)

    def __call__(self, parser, namespace, values, option_string=None):
        super().__call__(parser, namespace, CLIPBOARD, option_string)


def _io_parser():
    """
        flags shared by every subcommand. lowercase arg = input btw, only upperase is output
    """
    parser = argparse.ArgumentParser(add_help=False)
    parser.add_argument("-c", dest="clipboard_in", action="store_true",
                        help="read input from the clipboard")
    parser.add_argument("-C", dest="out", action=OrderedFlag,
                        help="write text output to the clipboard")
    parser.add_argument("-f", "--in", dest="input_file", metavar="FILE",
                        help="read input from file ('-' for stdin)")
    parser.add_argument("-F", "--out", dest="out", action=Ordered, metavar="FILE",
                        help="write text output to file ('-' for stdout)")
    parser.add_argument("-V", "--video-out", dest="out", action=Ordered, metavar="FILE",
                        help="render video output to file")
    parser.add_argument("-d", "--data-in", metavar="FILE",
                        help="read dataset from csv ('-' for stdin)")
    parser.add_argument("-D", "--data-out", metavar="FILE",
                        help="write dataset to csv ('-' for stdout)")
    parser.add_argument("-p", "--source", metavar="NAME", help="source profile")
    parser.add_argument("-x", "--export", dest="export", action=Ordered, metavar="NAME", help="export profile, repeatable")
    parser.add_argument("--month", metavar="YYYY-MM",
                        help="keep rows from this month only")
    parser.add_argument("--title", help="title available to templates")
    parser.add_argument("--subtitle", help="subtitle available to templates")
    parser.add_argument("--no-progress", action="store_true",
                        help="disable the progress bar (also: TOPAZ_NO_PROGRESS=1)")
    return parser


def build_parser():
    parser = argparse.ArgumentParser(prog="topaz",
                                     description="music ranking tool")
    parser.add_argument("--version", action="version", version=f"topaz {__version__}")
    subcommands = parser.add_subparsers(dest="command", required=True)
    shared = _io_parser()
    subcommands.add_parser("import", parents=[shared],
                           help="parse input and write a dataset")
    subcommands.add_parser("export", parents=[shared],
                           help="render a dataset through an export profile")
    subcommands.add_parser("download", parents=[shared],
                           help="download the #1 search result for each track")
    rank_parser = subcommands.add_parser(
        "rank", parents=[shared], help="score a dataset in $EDITOR and render it"
    )
    rank_parser.add_argument("-r", "--recover", action="store_true",
                             help="resume the last editor buffer instead of importing")
    rank_parser.add_argument("--no-ties", action="store_true",
                             help="skip the tie prompt, keep buffer order")
    return parser


def pair_exports(io_order):
    """
        group each -x with every output target that follows it, as typed
    """
    pairs = []
    leading = []
    for kind, value in io_order or []:
        if kind == "export":
            pairs.append([value, []])
        elif kind == "out":
            if pairs:
                pairs[-1][1].append(value)
            else:
                leading.append(value)

    if not pairs:
        if leading:
            raise TopazError(f"{len(leading)} output target(s) but no export profile. give an -x to write to them")
        return []

    for pair in pairs:
        if not pair[1] and leading:
            pair[1].append(leading.pop(0))
    if leading:
        pairs[0][1] = leading + pairs[0][1]

    unassigned = [name for name, targets in pairs if not targets]
    if unassigned and len(pairs) > 1:
        raise TopazError(f"export '{unassigned[0]}' has no output target. give one -F/-C per -x")
    for pair in pairs:
        if not pair[1]:
            pair[1].append(STDOUT)
    return [(name, targets) for name, targets in pairs]


def read_input(args, default_clipboard=False):
    if args.clipboard_in:
        return clipboard.paste()
    if args.input_file == "-":
        return sys.stdin.read()
    if args.input_file:
        with open(args.input_file, encoding="utf-8") as handle:
            return handle.read()
    if default_clipboard:
        return clipboard.paste()
    return sys.stdin.read()


def write_dataset(dataset, target):
    if target == "-":
        write_csv(dataset, sys.stdout)
        return
    with open(target, "w", encoding="utf-8", newline="") as handle:
        write_csv(dataset, handle)


def write_text(text, target):
    if target == CLIPBOARD:
        clipboard.copy(text)
        return
    if target in (STDOUT, "-", None):
        print(text)
        return
    with open(target, "w", encoding="utf-8") as handle:
        handle.write(text + "\n")


def apply_month(dataset, profile, args):
    if not args.month:
        return
    if not profile.date_field:
        raise TopazError(f"--month needs a date_field, which {profile.path.name} does not declare")
    try:
        since, until = month_bounds(args.month)
    except ValueError as exc:
        raise TopazError(str(exc)) from None
    filter_by_date(dataset, profile.date_field, since, until)
    if not args.title:
        args.title = month_title(args.month)


def render_exports(dataset, ranking, args):
    for name, targets in pair_exports(getattr(args, "io_order", None)):
        export = load_export(name)
        if isinstance(export, VideoExport):
            for target in targets:
                if target in (CLIPBOARD, STDOUT, "-"):
                    raise TopazError(f"video export '{name}' writes to a file. give -V FILE")
                render_video(dataset, export, target, ranking=ranking, title=args.title, subtitle=args.subtitle)
            continue
        text = render_text(
            dataset, export, ranking,
            title=args.title, subtitle=args.subtitle, warn=ranking is None,
        )
        for target in targets:
            write_text(text, target)


def run_import(args):
    if not args.source:
        raise TopazError("import needs a source profile (-p/--source)")
    profile = load_source(args.source)
    dataset = import_text(read_input(args, default_clipboard=True), profile)
    apply_month(dataset, profile, args)

    if args.data_out:
        write_dataset(dataset, args.data_out)
    else:
        print(f"{len(dataset)} entries", file=sys.stderr)
    return 0


def load_dataset(args):
    """
        without a source profile, fall back to a 0 to 10 scale with no band seperators
    """
    profile = load_source(args.source) if args.source else None
    separator = profile.list_separator if profile else DEFAULT_LIST_SEPARATOR

    if not args.data_in:
        raise TopazError("needs a dataset (-d/--data-in)")
    if args.data_in == "-":
        dataset = read_csv(sys.stdin, separator)
    else:
        with open(args.data_in, encoding="utf-8", newline="") as handle:
            dataset = read_csv(handle, separator)

    if profile:
        dataset.source_name = profile.name
        apply_month(dataset, profile, args)
    return dataset, (profile.ranking if profile else None)


def run_export(args):
    if not args.export:
        raise TopazError("export needs an export profile (-x/--export)")
    dataset, ranking = load_dataset(args)
    render_exports(dataset, ranking, args)
    if args.data_out:
        write_dataset(dataset, args.data_out)
    return 0


def run_download(args):
    profile = load_source(args.source) if args.source else None
    dataset, ranking = load_dataset(args)
    download_missing(dataset, profile, ranking)
    return 0


def run_rank(args):
    if not args.source:
        raise TopazError("rank needs a source profile (-p/--source)")
    profile = load_source(args.source)
    if profile.ranking is None:
        raise TopazError(f"{profile.path.name} has no [ranking] section")

    saved = last_dataset_path()
    if args.recover:
        if not saved.exists():
            raise TopazError(f"nothing to recover: {saved} does not exist")
        with open(saved, encoding="utf-8", newline="") as handle:
            dataset = read_csv(handle, profile.list_separator)
        dataset.source_name = profile.name
        if args.month and not args.title:
            args.title = month_title(args.month)
    else:
        dataset = import_text(read_input(args, default_clipboard=True), profile)
        apply_month(dataset, profile, args)
        if not dataset.entries:
            raise TopazError("nothing to rank: the input produced no entries")
        saved.parent.mkdir(parents=True, exist_ok=True)
        with open(saved, "w", encoding="utf-8", newline="") as handle:
            write_csv(dataset, handle)

    dataset.entries = rank(
        dataset.entries, profile.ranking,
        no_ties=args.no_ties, recover=args.recover,
    )

    render_exports(dataset, profile.ranking, args)
    if args.data_out:
        write_dataset(dataset, args.data_out)
    elif not args.export:
        print(f"{len(dataset)} entries ranked", file=sys.stderr)
    return 0


COMMANDS = {"import": run_import, "export": run_export, "rank": run_rank, "download": run_download}


def main(argv=None):
    args = build_parser().parse_args(argv)
    progress.set_enabled(False if args.no_progress else None)
    try:
        return COMMANDS[args.command](args)
    except TopazError as exc:
        print(f"topaz: {exc}", file=sys.stderr)
        return 1
    except BrokenPipeError:
        return 0
    except KeyboardInterrupt:
        print("topaz: aborted", file=sys.stderr)
        return 130
    return 67
