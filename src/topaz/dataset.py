"""
    the in-memory ranking and its csv serialization
    dataset usage as is
"""

import csv
from dataclasses import dataclass, field
from decimal import Decimal, InvalidOperation

from topaz.score import format_score

# a source profile can set its own list_separator!!
DEFAULT_LIST_SEPARATOR = " | "
META_COLUMNS = ("Score", "Reasoning", "Placement")


@dataclass
class Entry:
    """
        one track: its imported and derived fields+ ranking state.
    """

    fields: dict = field(default_factory=dict)
    score: Decimal | None = None
    reasoning: str | None = None
    placement: int | None = None

    def display(self):
        """
            the left-hand side of a rank buffer line
        """
        artists = self.fields.get("Artists", "")
        if isinstance(artists, list):
            artists = ", ".join(artists)
        title = self.fields.get("Title", "")
        return f"{artists} - {title}"


@dataclass
class Dataset:
    """
        a set of entries and column order
    """

    entries: list = field(default_factory=list)
    columns: tuple = ()
    source_name: str = ""
    ranking: object = None
    list_separator: str = DEFAULT_LIST_SEPARATOR

    def __len__(self):
        return len(self.entries)


def _flatten(value, list_separator):
    if isinstance(value, list):
        return list_separator.join(value)
    return "" if value is None else str(value)


def write_csv(dataset, handle):
    """
        imported fields, then derived, then Score/Reasoning/Placement.
    """
    writer = csv.writer(handle, lineterminator="\n")
    writer.writerow(list(dataset.columns) + list(META_COLUMNS))
    for entry in dataset.entries:
        row = [
            _flatten(entry.fields.get(name), dataset.list_separator)
            for name in dataset.columns
        ]
        row.append("" if entry.score is None else format_score(entry.score))
        row.append(entry.reasoning or "")
        row.append("" if entry.placement is None else str(entry.placement))
        writer.writerow(row)


def read_csv(handle, list_separator=DEFAULT_LIST_SEPARATOR):
    """
        read a topaz csv. restore scores and split list fields.

        a value containing list_separator is restored as a list: that separator is
        the documented serialisation, so splitting on it is the round-trip. pass the
        source profile's separator when one is known.
    """
    reader = csv.reader(handle)
    try:
        header = next(reader)
    except StopIteration:
        return Dataset()

    columns = tuple(name for name in header if name not in META_COLUMNS)
    dataset = Dataset(columns=columns, list_separator=list_separator)
    for row in reader:
        if not any(cell.strip() for cell in row):
            continue
        row = list(row) + [""] * (len(header) - len(row))
        values = dict(zip(header, row))
        entry = Entry(
            fields={
                name: (
                    values[name].split(list_separator)
                    if list_separator in values[name]
                    else values[name]
                )
                for name in columns
            }
        )
        raw_score = values.get("Score", "").strip()
        if raw_score:
            try:
                entry.score = Decimal(raw_score)
            except InvalidOperation:
                entry.score = None
        entry.reasoning = values.get("Reasoning", "") or None
        raw_placement = values.get("Placement", "").strip()
        if raw_placement.isdigit():
            entry.placement = int(raw_placement)
        dataset.entries.append(entry)
    return dataset
