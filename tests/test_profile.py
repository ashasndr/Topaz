from decimal import Decimal

import pytest

from topaz.errors import ProfileError, TopazError
from topaz.profile import load_export, load_source

BANDS = """
[ranking]
min_score = 0
max_score = 10
step = 0.1

[[ranking.bands]]
from = 0
to = 5
label = "low"

[[ranking.bands]]
from = 5
to = 10
label = "high"
"""


def test_extends_merges_tables_key_by_key(profiles_root):
    profile = load_source("ncs", root=profiles_root)
    colour = profile.derived["Colour"]
    # map comes from the child, default survives from _base
    assert colour.map["Trap"] == "#7DFF4B"
    assert colour.default == "#FFFFFF"


def test_extends_inherits_scalars_and_field_rules(profiles_root):
    profile = load_source("ncs", root=profiles_root)
    assert profile.delimiter == "\t"
    assert profile.date_field == "Date"
    assert profile.fields["Artists"].split == " | "


def test_child_overrides_parent_scalar(profiles_root):
    profile = load_source("topaz-csv", root=profiles_root)
    assert profile.delimiter == ","
    assert profile.has_header is True


def test_discard_columns_dropped_from_output(profiles_root):
    profile = load_source("topaz-csv", root=profiles_root)
    assert "_" not in profile.kept_columns
    # Score/Reasoning/Placement are discarded, the rest survive
    assert profile.kept_columns[-1] == "BrandEmoji"
    assert len(profile.columns) == 14


def test_derived_names_are_not_duplicated_as_columns(profiles_root):
    """
        topaz-csv declares Colour/Emoji as columns and inherits derived rules
        for both; the csv header must not list them twice.
    """
    profile = load_source("topaz-csv", root=profiles_root)
    columns = profile.output_columns
    assert len(columns) == len(set(columns))
    assert columns.count("Colour") == 1


def test_last_band_is_closed(profiles_root):
    ranking = load_source("ncs", root=profiles_root).ranking
    assert ranking.band_for(Decimal("10")) == ":heart:"
    assert ranking.band_for(Decimal("8")) == ":heart:"
    assert ranking.band_for(Decimal("7.9")) == ":+1:"
    assert ranking.band_for(Decimal("0")) == ":x:"


def test_private_profile_cannot_be_selected(profiles_root):
    with pytest.raises(TopazError, match="meant to be extended"):
        load_source("_base", root=profiles_root)


def test_missing_profile_names_the_file(tmp_path):
    with pytest.raises(ProfileError, match="nope.toml: no such profile"):
        load_source("nope", root=tmp_path)


def test_columns_required(write_profile, tmp_path):
    write_profile('name = "x"\n')
    with pytest.raises(ProfileError, match="columns: is required"):
        load_source("probe", root=tmp_path)


def test_duplicate_columns_rejected(write_profile, tmp_path):
    write_profile('columns = ["A", "A"]\n')
    with pytest.raises(ProfileError, match="duplicate names"):
        load_source("probe", root=tmp_path)


def test_unknown_key_rejected(write_profile, tmp_path):
    write_profile('columns = ["A"]\ncolour = "nope"\n')
    with pytest.raises(ProfileError, match="unknown keys"):
        load_source("probe", root=tmp_path)


def test_derived_from_must_be_a_column(write_profile, tmp_path):
    write_profile('columns = ["A"]\n[derived.X]\nfrom = "Missing"\n')
    with pytest.raises(ProfileError, match="not a declared column"):
        load_source("probe", root=tmp_path)


def test_band_gap_names_the_pair(write_profile, tmp_path):
    body = 'columns = ["A"]\n' + BANDS.replace("from = 5\nto = 10", "from = 6\nto = 10")
    write_profile(body)
    with pytest.raises(ProfileError, match=r"gap between \[0, 5\) and \[6, 10\)"):
        load_source("probe", root=tmp_path)


def test_band_overlap_names_the_pair(write_profile, tmp_path):
    body = 'columns = ["A"]\n' + BANDS.replace("from = 5\nto = 10", "from = 4\nto = 10")
    write_profile(body)
    with pytest.raises(ProfileError, match=r"overlap between \[0, 5\) and \[4, 10\)"):
        load_source("probe", root=tmp_path)


def test_bands_must_reach_max_score(write_profile, tmp_path):
    body = 'columns = ["A"]\n' + BANDS.replace("to = 10\nlabel = \"high\"", "to = 9\nlabel = \"high\"")
    write_profile(body)
    with pytest.raises(ProfileError, match="must end at max_score"):
        load_source("probe", root=tmp_path)


def test_bands_must_start_at_min_score(write_profile, tmp_path):
    body = 'columns = ["A"]\n' + BANDS.replace("from = 0\nto = 5", "from = 1\nto = 5")
    write_profile(body)
    with pytest.raises(ProfileError, match="must start at min_score"):
        load_source("probe", root=tmp_path)


def test_two_levels_of_inheritance_rejected(write_profile, tmp_path):
    write_profile('columns = ["A"]\n', name="_grand.toml")
    write_profile('extends = "_grand"\ncolumns = ["A"]\n', name="_mid.toml")
    write_profile('extends = "_mid"\ncolumns = ["A"]\n')
    with pytest.raises(ProfileError, match="only 1 level of inheritance"):
        load_source("probe", root=tmp_path)


def test_bad_regex_in_filter_fails_at_load(write_profile, tmp_path):
    write_profile('columns = ["Title"]\n[[filters]]\nfield = "Title"\nexclude_match = ["("]\n')
    with pytest.raises(ProfileError, match="bad regex"):
        load_source("probe", root=tmp_path)


def test_export_profile_parses(profiles_root):
    export = load_export("ncs-emoji", root=profiles_root)
    assert "{Placement}" in export.text.format
    assert export.text.band_separator == "-=-=-= {band} =-=-=-"
    assert export.text.prepend_file.startswith("# Ranking {source}")


def test_export_requires_format(write_profile, tmp_path):
    write_profile("[export.text]\n", name="bad.toml", kind="exports")
    with pytest.raises(ProfileError, match="export.text.format: is required"):
        load_export("bad", root=tmp_path)


def test_load_export_dispatches_to_video(write_profile, tmp_path):
    from topaz.export_video import VideoExport

    write_profile(
        "[export.video]\nwidth = 320\n\n[export.video.elements.T]\ntext = \"{Title}\"\n",
        name="vid.toml",
        kind="exports",
    )
    export = load_export("vid", root=tmp_path)
    assert isinstance(export, VideoExport)
    assert export.width == 320


def test_export_unknown_stat_rejected(write_profile, tmp_path):
    write_profile(
        '[export.text]\nformat = "x"\n'
        '[[export.text.aggregates]]\nname = "a"\nstat = "nope"\nfield = "Score"\n',
        name="bad.toml",
        kind="exports",
    )
    with pytest.raises(ProfileError, match="unknown stat"):
        load_export("bad", root=tmp_path)
