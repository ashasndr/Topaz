import datetime

import pytest

from topaz.importer import filter_by_date, import_text, month_bounds, month_title
from topaz.profile import load_source


def test_imports_fixture_and_applies_derived(profiles_root, ncs_tsv):
    profile = load_source("ncs", root=profiles_root)
    dataset = import_text(ncs_tsv, profile)
    first = dataset.entries[0]
    assert first.fields["Artists"] == ["CXSMPX", "SAY3AM"]
    assert first.fields["Title"] == "liar"
    assert first.fields["Emoji"] == ":GreenCircle:"
    assert first.fields["Colour"] == "#7DFF4B"
    assert first.fields["BrandEmoji"] == ""


def test_header_row_is_skipped(profiles_root, ncs_tsv):
    profile = load_source("ncs", root=profiles_root)
    dataset = import_text(ncs_tsv, profile)
    assert all(entry.fields["Date"] != "Date" for entry in dataset.entries)


def test_brand_emoji_marks_sub_label(profiles_root, ncs_tsv):
    profile = load_source("ncs", root=profiles_root)
    dataset = import_text(ncs_tsv, profile)
    internet_sounds = [
        entry for entry in dataset.entries if entry.fields["Brand"] == "I"
    ]
    assert internet_sounds
    assert all(
        entry.fields["BrandEmoji"] == ":internetsounds:" for entry in internet_sounds
    )


def test_filters_drop_release_types(profiles_root, ncs_tsv):
    profile = load_source("ncs", root=profiles_root)
    dataset = import_text(ncs_tsv, profile)
    genres = {entry.fields["Genre"] for entry in dataset.entries}
    assert not genres & {"EP", "Album", "Compilation", "Double Single"}


def test_unmapped_genre_falls_back_to_default(profiles_root, ncs_tsv):
    profile = load_source("ncs", root=profiles_root)
    dataset = import_text(ncs_tsv, profile)
    rock = next(e for e in dataset.entries if e.fields["Genre"] == "Rock")
    assert rock.fields["Emoji"] == ":WhiteCircle:"
    assert rock.fields["Colour"] == "#FFFFFF"


def test_short_rows_pad_and_long_rows_truncate(write_profile, tmp_path):
    write_profile('columns = ["A", "B", "C"]\n')
    profile = load_source("probe", root=tmp_path)
    dataset = import_text("1\t2\n1\t2\t3\t4\n", profile)
    assert dataset.entries[0].fields == {"A": "1", "B": "2", "C": ""}
    assert dataset.entries[1].fields == {"A": "1", "B": "2", "C": "3"}


def test_discarded_columns_are_not_imported(write_profile, tmp_path):
    write_profile('columns = ["A", "_", "C"]\n')
    profile = load_source("probe", root=tmp_path)
    dataset = import_text("1\t2\t3\n", profile)
    assert dataset.entries[0].fields == {"A": "1", "C": "3"}


def test_split_and_strip(write_profile, tmp_path):
    write_profile('columns = ["Artists"]\n[fields.Artists]\nsplit = " | "\n')
    profile = load_source("probe", root=tmp_path)
    dataset = import_text("  a |  b | c  \n", profile)
    assert dataset.entries[0].fields["Artists"] == ["a", "b", "c"]


def test_regex_filter(write_profile, tmp_path):
    write_profile(
        'columns = ["Title"]\n'
        '[[filters]]\nfield = "Title"\nexclude_match = ["(?i)\\\\(remix\\\\)$"]\n'
    )
    profile = load_source("probe", root=tmp_path)
    dataset = import_text("keep me\nSomething (Remix)\n", profile)
    assert [e.fields["Title"] for e in dataset.entries] == ["keep me"]


def test_comma_delimiter_respects_quoting(write_profile, tmp_path):
    write_profile('delimiter = ","\ncolumns = ["A", "B"]\n')
    profile = load_source("probe", root=tmp_path)
    dataset = import_text('1,"two, with comma"\n', profile)
    assert dataset.entries[0].fields["B"] == "two, with comma"


def test_blank_lines_ignored(write_profile, tmp_path):
    write_profile('columns = ["A"]\n')
    profile = load_source("probe", root=tmp_path)
    assert len(import_text("1\n\n  \n2\n", profile)) == 2


def test_month_bounds_and_title():
    assert month_bounds("2026-12") == (
        datetime.date(2026, 12, 1),
        datetime.date(2026, 12, 31),
    )
    assert month_bounds("2026-02") == (
        datetime.date(2026, 2, 1),
        datetime.date(2026, 2, 28),
    )
    assert month_title("2026-12") == "December 2026"


def test_month_bounds_rejects_bad_month():
    with pytest.raises(ValueError):
        month_bounds("2026-13")


def test_date_filter_keeps_inclusive_bounds(profiles_root, ncs_tsv):
    profile = load_source("ncs", root=profiles_root)
    dataset = import_text(ncs_tsv, profile)
    since, until = month_bounds("2026-12")
    filter_by_date(dataset, profile.date_field, since, until)
    assert dataset.entries
    for entry in dataset.entries:
        parsed = datetime.date.fromisoformat(entry.fields["Date"])
        assert since <= parsed <= until
