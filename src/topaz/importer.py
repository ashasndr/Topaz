"""
    turns a source into a dataset

    column mapping, then field transforms, then filters, then derived fields.
"""

import csv
from datetime import date

from topaz.dataset import Dataset, Entry
from topaz.profile import DISCARD


def _split_rows(text, delimiter):
    lines = [line for line in text.splitlines() if line.strip()]
    if len(delimiter) != 1:
        return [line.split(delimiter) for line in lines]
    if delimiter == ",":
        return list(csv.reader(lines))
    return list(csv.reader(lines, delimiter=delimiter, quoting=csv.QUOTE_NONE))


def _map_columns(row, columns):
    padded = list(row) + [""] * (len(columns) - len(row))
    return {
        name: padded[i] for i, name in enumerate(columns) if name != DISCARD
    }


def _apply_field_rules(fields, rules):
    for name, value in list(fields.items()):
        rule = rules.get(name)
        if rule is None:
            fields[name] = value.strip()
            continue
        if rule.strip:
            value = value.strip()
        if rule.split:
            parts = [part.strip() for part in value.split(rule.split)]
            fields[name] = [part for part in parts if part]
        else:
            fields[name] = value
    return fields


def _dropped_by_filters(fields, filters):
    for rule in filters:
        if rule.field_name not in fields:
            continue
        if rule.matches(fields[rule.field_name]):
            return True
    return False


def import_text(text, profile):
    """
        parse raw input against a source profile into a dataset
    """
    rows = _split_rows(text, profile.delimiter)
    if profile.has_header and rows:
        rows = rows[1:]

    entries = []
    for row in rows:
        fields = _map_columns(row, profile.columns)
        fields = _apply_field_rules(fields, profile.fields)
        if _dropped_by_filters(fields, profile.filters):
            continue
        for name, rule in profile.derived.items():
            fields[name] = rule.value_for(fields.get(rule.source_field, ""))
        entries.append(Entry(fields=fields))

    return Dataset(
        entries=entries,
        columns=profile.output_columns,
        source_name=profile.name,
        ranking=profile.ranking,
        list_separator=profile.list_separator,
    )


def _parse_date(value):
    try:
        return date.fromisoformat(value.strip())
    except ValueError:
        return None


def filter_by_date(dataset, date_field, since=None, until=None):
    """
        keep entries whose date_field falls within since to until.
        rows with an unparseable date are dropped when any bound is given.
    """
    if since is None and until is None:
        return dataset
    kept = []
    for entry in dataset.entries:
        parsed = _parse_date(str(entry.fields.get(date_field, "")))
        if parsed is None:
            continue
        if since is not None and parsed < since:
            continue
        if until is not None and parsed > until:
            continue
        kept.append(entry)
    dataset.entries = kept
    return dataset


def month_bounds(month):
    """
        'YYYY-MM' -> (first day, last day). raises ValueError when malformed.
    """
    year_text, _, month_text = month.partition("-")
    year, month_number = int(year_text), int(month_text)
    if not 1 <= month_number <= 12:
        raise ValueError(f"{month!r} is not a valid month")
    first = date(year, month_number, 1)
    last = date(year + (month_number == 12), (month_number % 12) + 1, 1)
    return first, date.fromordinal(last.toordinal() - 1)


def month_title(month):
    """
        default --title for a --month filter, e.g. 'December 2026'.
    """
    first, _ = month_bounds(month)
    return first.strftime("%B %Y")
