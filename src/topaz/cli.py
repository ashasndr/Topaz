"""
    cli entry point
"""

import argparse
import sys

from topaz import __version__
from topaz.dataset import DEFAULT_LIST_SEPARATOR, read_csv, write_csv
from topaz.errors import TopazError
from topaz.export_text import render_text
from topaz.importer import filter_by_date, import_text, month_bounds, month_title
from topaz.profile import load_export, load_source


def _io_parser():
    """
        flags shared by every subcommand. lowercase arg = input btw, only upperase is output
    """
    parser = argparse.ArgumentParser(add_help=False)
    parser.add_argument("-f", "--in", dest="input_file", metavar="FILE",
                        help="read input from file ('-' for stdin)")
    parser.add_argument("-F", "--out", metavar="FILE", action="append", default=[],
                        help="write text output to file ('-' for stdout)")
    parser.add_argument("-d", "--data-in", metavar="FILE",
                        help="read dataset from csv ('-' for stdin)")
    parser.add_argument("-D", "--data-out", metavar="FILE",
                        help="write dataset to csv ('-' for stdout)")
    parser.add_argument("-p", "--source", metavar="NAME", help="source profile")
    parser.add_argument("-x", "--export", metavar="NAME", action="append", default=[],
                        help="export profile, repeatable")
    parser.add_argument("--month", metavar="YYYY-MM",
                        help="keep rows from this month only")
    parser.add_argument("--title", help="title available to templates")
    parser.add_argument("--subtitle", help="subtitle available to templates")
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
    return parser


def read_input(args):
    if args.input_file in (None, "-"):
        return sys.stdin.read()
    with open(args.input_file, encoding="utf-8") as handle:
        return handle.read()


def write_dataset(dataset, target):
    if target == "-":
        write_csv(dataset, sys.stdout)
        return
    with open(target, "w", encoding="utf-8", newline="") as handle:
        write_csv(dataset, handle)


def write_text(text, target):
    if target in (None, "-"):
        print(text)
        return
    with open(target, "w", encoding="utf-8") as handle:
        handle.write(text + "\n")


def apply_month(dataset, profile, args):
    if not args.month:
        return
    if not profile.date_field:
        raise TopazError(
            f"--month needs a date_field, which {profile.path.name} does not declare"
        )
    try:
        since, until = month_bounds(args.month)
    except ValueError as exc:
        raise TopazError(str(exc)) from None
    filter_by_date(dataset, profile.date_field, since, until)
    if not args.title:
        args.title = month_title(args.month)


def run_import(args):
    if not args.source:
        raise TopazError("import needs a source profile (-p/--source)")
    profile = load_source(args.source)
    dataset = import_text(read_input(args), profile)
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
        raise TopazError("export needs a dataset (-d/--data-in)")
    if args.data_in == "-":
        dataset = read_csv(sys.stdin, separator)
    else:
        with open(args.data_in, encoding="utf-8", newline="") as handle:
            dataset = read_csv(handle, separator)

    ranking = profile.ranking if profile else None
    if profile:
        dataset.source_name = profile.name
        apply_month(dataset, profile, args)
    return dataset, ranking


def run_export(args):
    if not args.export:
        raise TopazError("export needs an export profile (-x/--export)")
    dataset, ranking = load_dataset(args)

    targets = list(args.out)
    if len(targets) > 1 and len(targets) != len(args.export):
        raise TopazError(
            f"{len(args.export)} export profiles but {len(targets)} -F targets; "
            "give one -F per export, or none for stdout"
        )
    if len(args.export) > 1 and len(targets) == 1:
        raise TopazError(
            "two text exports cannot share a single -F; give one -F per export"
        )

    for index, name in enumerate(args.export):
        export = load_export(name)
        text = render_text(
            dataset,
            export,
            ranking,
            title=args.title,
            subtitle=args.subtitle,
            warn=ranking is None,
        )
        write_text(text, targets[index] if index < len(targets) else None)

    if args.data_out:
        write_dataset(dataset, args.data_out)
    return 0


COMMANDS = {"import": run_import, "export": run_export}


def main(argv=None):
    args = build_parser().parse_args(argv)
    try:
        return COMMANDS[args.command](args)
    except TopazError as exc:
        print(f"topaz: {exc}", file=sys.stderr)
        return 1
    except BrokenPipeError:
        return 0
    return 67
