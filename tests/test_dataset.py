import io
from decimal import Decimal

from topaz.dataset import Dataset, Entry, read_csv, write_csv
from topaz.importer import import_text
from topaz.profile import load_source


def _round_trip(dataset):
    buffer = io.StringIO()
    write_csv(dataset, buffer)
    buffer.seek(0)
    return read_csv(buffer)


def test_header_is_fields_then_meta():
    dataset = Dataset(entries=[Entry(fields={"A": "1"})], columns=("A",))
    buffer = io.StringIO()
    write_csv(dataset, buffer)
    assert buffer.getvalue().splitlines()[0] == "A,Score,Reasoning,Placement"


def test_lists_serialise_joined_by_pipe():
    dataset = Dataset(
        entries=[Entry(fields={"Artists": ["a", "b"]})], columns=("Artists",)
    )
    buffer = io.StringIO()
    write_csv(dataset, buffer)
    assert "a | b" in buffer.getvalue()


def test_score_reasoning_placement_round_trip():
    entry = Entry(
        fields={"Title": "x"},
        score=Decimal("8.5"),
        reasoning="great, switchup",
        placement=1,
    )
    back = _round_trip(Dataset(entries=[entry], columns=("Title",)))
    assert back.entries[0].score == Decimal("8.5")
    assert back.entries[0].reasoning == "great, switchup"
    assert back.entries[0].placement == 1


def test_whole_scores_drop_trailing_zero():
    entry = Entry(fields={"Title": "x"}, score=Decimal("7.0"))
    buffer = io.StringIO()
    write_csv(Dataset(entries=[entry], columns=("Title",)), buffer)
    assert ",7," in buffer.getvalue()


def test_unscored_entry_round_trips_as_none():
    back = _round_trip(Dataset(entries=[Entry(fields={"Title": "x"})], columns=("Title",)))
    assert back.entries[0].score is None
    assert back.entries[0].placement is None


def test_multi_artist_lists_survive_round_trip(profiles_root, ncs_tsv):
    profile = load_source("ncs", root=profiles_root)
    dataset = import_text(ncs_tsv, profile)
    back = _round_trip(dataset)
    assert len(back) == len(dataset)
    for before, after in zip(dataset.entries, back.entries):
        artists = before.fields["Artists"]
        if isinstance(artists, list) and len(artists) > 1:
            assert after.fields["Artists"] == artists


def test_entry_display_joins_artists():
    entry = Entry(fields={"Artists": ["CXSMPX", "SAY3AM"], "Title": "liar"})
    assert entry.display() == "CXSMPX, SAY3AM - liar"


def test_profile_declared_list_separator(write_profile, tmp_path):
    """
        a dataset serialises lists with its source profile's list_separator.
    """
    write_profile(
        'columns = ["Artists"]\nlist_separator = " ; "\n'
        '[fields.Artists]\nsplit = " | "\n'
    )
    profile = load_source("probe", root=tmp_path)
    dataset = import_text("a | b\n", profile)
    assert dataset.list_separator == " ; "

    buffer = io.StringIO()
    write_csv(dataset, buffer)
    assert "a ; b" in buffer.getvalue()

    buffer.seek(0)
    back = read_csv(buffer, list_separator=" ; ")
    assert back.entries[0].fields["Artists"] == ["a", "b"]


def test_list_separator_defaults_to_pipe(profiles_root):
    assert load_source("ncs", root=profiles_root).list_separator == " | "
